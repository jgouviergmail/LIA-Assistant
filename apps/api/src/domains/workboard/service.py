"""Workboard service: who may do what to a ticket, and the bounds it obeys.

**This is where the invariants the database cannot express live.** Proved on
a real PostgreSQL server, 2026-09-09 (``tests/integration/domains/workboard``): a CHECK
spanning two columns a foreign-key action can touch is violable whatever its
direction, because cascade order is not fixed and ``CHECK`` cannot be
``DEFERRABLE``. So « a peer assignment is authorised by an accepted
connection » is checked HERE, at every write, which is also D8's rule: a share
is re-resolved at execution time and never trusted from a stored row.

Rights, by the caller's relation to the row (spec §8):

- the **owner** may do anything, delete included;
- a peer **holder** may change status, priority and dates, comment, set their
  own follow flag, and hand the ticket back — never rewrite the owner's words,
  never delete, never pass it to a third person, and never hand it to their
  own LIA.

That last refusal is one rule seen from two sides: the instruction is the
owner's words, and running it unattended with the other account's tools would
put that account's data into a comment the owner reads.

Refusals are stable codes (:class:`WorkboardError`) through
``raise_invalid_input``; a ticket the caller cannot see is a neutral 404, so a
stranger cannot probe whether an id exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import raise_invalid_input, raise_not_found_or_unauthorized
from src.core.time_utils import now_utc
from src.domains.shared.display_query import DisplayQuery
from src.domains.users.models import User
from src.domains.workboard.answers import Answer, comment_answer, validate_answer
from src.domains.workboard.assignment_notifications import (
    TicketNotice,
    collect_act_notices,
    collect_assignment_notices,
)
from src.domains.workboard.board_queries import BoardFilters
from src.domains.workboard.category_service import WorkboardCategoryService
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    TicketEventKind,
    TicketStatus,
    WorkboardError,
)
from src.domains.workboard.creation_fence import lock_creation_scope
from src.domains.workboard.feedback_lanes import (
    Filing,
    LaneMove,
    end_lias_part,
    lane_holder,
    lane_move,
    new_holder_follows,
    signed_as,
)
from src.domains.workboard.field_changes import (
    set_dates,
    set_follow,
    set_priority,
    set_run_choices,
    set_words,
)
from src.domains.workboard.field_rules import (
    check_dates,
    clean_comment,
    clean_description,
    clean_done_when,
    clean_title,
    valid_priority,
    valid_status,
)
from src.domains.workboard.history import holder_fields
from src.domains.workboard.link_service import asked_order, write_order
from src.domains.workboard.models import WorkboardComment, WorkboardTicket, WorkboardTicketEvent
from src.domains.workboard.notifications import WorkboardEvent, comment_run_id, event_run_id
from src.domains.workboard.peer_holders import has_accepted_connection, resolve_connected_user
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import BoardSummary, CommentCreate, TicketCreate, TicketUpdate
from src.domains.workboard.summary_queries import build_board_summary
from src.domains.workboard.withdrawal import withdraw_source

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class TicketBundle:
    """A ticket with everything its detail panel shows.

    Attributes:
        ticket: The row itself.
        children: Its sub-tickets, in board order.
        comments: Its thread, oldest first.
        events: Its history, oldest first.
    """

    ticket: WorkboardTicket
    children: list[WorkboardTicket]
    comments: list[WorkboardComment]
    events: list[WorkboardTicketEvent]


class WorkboardService:
    """Business rules of the board."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        ticket_notices: list[TicketNotice] | None = None,
        mutation_events: list[WorkboardTicketEvent] | None = None,
    ) -> None:
        self.db = db
        self.repo = WorkboardRepository(db)
        # Which lane a ticket is filed under is the categories' rule, not a
        # second copy of it here.
        self.categories = WorkboardCategoryService(db)
        # Collected, never sent from here: the caller sends them once its
        # transaction has committed (`dispatch_committed_ticket_notices`).
        self.ticket_notices: list[TicketNotice] = [] if ticket_notices is None else ticket_notices
        self.mutation_events = mutation_events

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _peers_enabled() -> bool:
        """Whether this instance runs the peers feature at all."""
        return bool(getattr(settings, "peers_enabled", False))

    async def _has_accepted_connection(self, user_a: UUID, user_b: UUID) -> bool:
        """Whether the two accounts are connected, right now.

        Re-resolved at every write rather than read from a stored column: the
        world moves between a ticket's creation and its next edit, and a stale
        authorisation is exactly what ADR-263's gate exists to refuse.

        Args:
            user_a: One side.
            user_b: The other side.

        Returns:
            True when an ACCEPTED connection joins them.
        """
        return await has_accepted_connection(self.db, user_a, user_b)

    async def _visible_or_404(
        self,
        ticket_id: UUID,
        user_id: UUID,
        *,
        for_update: bool = False,
        prospective_holder: UUID | None = None,
    ) -> WorkboardTicket:
        """The ticket, if it is on this user's board.

        Args:
            ticket_id: The ticket.
            user_id: The caller.

        Returns:
            The row.

        Raises:
            ResourceNotFoundError: When it does not exist, or is not theirs —
                the same answer for both, so an id cannot be probed.
        """
        ticket = await self.repo.get_visible(
            ticket_id, user_id, for_update=for_update, prospective_holder=prospective_holder
        )
        if ticket is None:
            raise_not_found_or_unauthorized("ticket", ticket_id)
        return ticket

    @staticmethod
    def _actor_kind(ticket: WorkboardTicket, user_id: UUID) -> str:
        """How the caller signs an event or a comment on this ticket (``signed_as``)."""
        return signed_as(ticket.owner_user_id, ticket.assignee_kind, user_id)

    async def _resolve_assignment(
        self, owner_id: UUID, assignee: str | None, assignee_user_id: UUID | None
    ) -> tuple[str, UUID | None]:
        """Turn a request into the stored ``(kind, holder)`` pair.

        NULL is « the owner holds it », so naming the owner — by ``me`` or by
        their own id — stores NULL rather than the id. That single convention
        is what lets a departing peer release a ticket through a foreign-key
        action instead of a maintenance job.

        Args:
            owner_id: The board's owner.
            assignee: ``me`` | ``lia`` | None.
            assignee_user_id: A peer's id, or None.

        Returns:
            The kind and the holder to store.

        Raises:
            ValidationError: Peers disabled, or no accepted connection.
        """
        if assignee_user_id is not None and assignee_user_id != owner_id:
            if not self._peers_enabled():
                raise_invalid_input(WorkboardError.PEERS_DISABLED.value)
            if not await self._has_accepted_connection(owner_id, assignee_user_id):
                raise_invalid_input(WorkboardError.ASSIGNEE_NOT_CONNECTED.value)
            return AssigneeKind.HUMAN.value, assignee_user_id
        if assignee == "lia":
            return AssigneeKind.LIA.value, None
        return AssigneeKind.HUMAN.value, None

    async def resolve_connected_user_id(self, owner_id: UUID, name: str) -> UUID:
        """The account a NAME refers to, among this user's connections.

        The chat says « give this ticket to Marie »; the board stores an id. The
        resolution lives HERE rather than in the tool because the service
        already owns who may hold a ticket, and a tool deciding it again would
        be a second authority on the same question.

        The rule itself — the full name, or a first name that designates ONE
        accepted connection, an ambiguity refused rather than guessed at — is
        ``peer_holders.resolve_connected_user``; the chat's path is a draft the
        person confirms, holder named.

        Args:
            owner_id: The board's owner.
            name: The name as the person said it.

        Returns:
            The connected account's id.

        Raises:
            ValidationError: Peers are off, nobody matches, or several do.
        """
        if not self._peers_enabled():
            raise_invalid_input(WorkboardError.PEERS_DISABLED.value)
        return await resolve_connected_user(self.db, owner_id, name)

    async def _event(
        self,
        ticket: WorkboardTicket,
        actor: User | None,
        kind: TicketEventKind,
        payload: dict[str, object] | None = None,
    ) -> WorkboardTicketEvent:
        """Append one history entry.

        Args:
            ticket: The ticket it happened to.
            actor: Who did it; None when LIA did.
            kind: What happened.
            payload: Bounded facts, never free text.

        Returns:
            The flushed event row, whose id names the act.
        """
        event = await self.repo.add_event(
            ticket_id=ticket.id,
            actor_kind=(
                ActorKind.LIA.value if actor is None else self._actor_kind(ticket, actor.id)
            ),
            actor_user_id=None if actor is None else actor.id,
            kind=kind.value,
            payload=payload,
        )
        if self.mutation_events is not None:
            self.mutation_events.append(event)
        return event

    # ----------------------------------------------------------------- create

    async def validate_creation(
        self, actor: User, data: TicketCreate
    ) -> tuple[TicketCreate, str, UUID | None]:
        """Return source-normalized values and assignment, with no insert or notification."""
        title = clean_title(data.title)
        description = clean_description(data.description)
        status = valid_status(data.status)
        priority = valid_priority(data.priority)
        check_dates(data.start_at, data.due_at)
        if await self.repo.count_owned(actor.id) >= settings.workboard_max_tickets_per_user:
            raise_invalid_input(WorkboardError.TOO_MANY_TICKETS.value)
        parent = None if data.parent_id is None else await self._check_parent(actor, data.parent_id)
        # A built-in lane decides the holder: the administration, nobody named.
        kind, holder = (
            lane_holder(data.assignee, data.assignee_user_id, actor.id)
            if data.feedback_lane is not None
            else await self._resolve_assignment(actor.id, data.assignee, data.assignee_user_id)
        )
        return (
            data.model_copy(
                update={
                    "title": title,
                    "description": description,
                    "done_when": clean_done_when(data.done_when),
                    # The order is refused HERE, before anything is written: a
                    # ticket never exists a moment without the wait it was asked.
                    "after": await asked_order(self.db, actor.id, None, data.after),
                    "status": status,
                    "priority": priority,
                    # NORMALISED here, never in `create`: the assistant's
                    # confirmation compares the stored row to this copy, field
                    # by field, so a lane inherited later would read as a
                    # creation that differs from what was approved.
                    "category_id": await self.categories.creation_category(
                        actor.id, data.category_id, parent, feedback_lane=data.feedback_lane
                    ),
                    # Whoever files feedback is told what becomes of it.
                    "follow": data.follow or data.feedback_lane is not None,
                }
            ),
            kind,
            holder,
        )

    async def create(
        self,
        actor: User,
        data: TicketCreate,
        *,
        ticket_id: UUID | None = None,
        created_run_id: str | None = None,
    ) -> WorkboardTicket:
        """Create a ticket on the caller's board.

        Args:
            actor: The owner-to-be.
            data: The request.
            ticket_id: The id the row takes, when its caller approved one.
            created_run_id: The chat turn that asked for it, when one did: the
                registers' join key, kept so the turn can be read again.

        Returns:
            The created row, flushed — the caller owns the commit.

        Raises:
            ValidationError: Any bound or assignment rule.
            ResourceNotFoundError: An unknown or invisible parent.
        """
        await lock_creation_scope(self.db, actor.id, data)
        data, kind, holder = await self.validate_creation(actor, data)
        status = data.status
        values: dict[str, object] = {
            "owner_user_id": actor.id,
            "parent_id": data.parent_id,
            "title": data.title,
            "description": data.description,
            "done_when": data.done_when,
            "close_when_met": data.close_when_met,
            "status": status,
            "priority": data.priority,
            "start_at": data.start_at,
            "due_at": data.due_at,
            "assignee_kind": kind,
            "assignee_user_id": holder,
            "execution_mode": data.execution_mode,
            "category_id": data.category_id,
            "feedback_lane": data.feedback_lane,
            "position": await self.repo.next_position(actor.id, status),
            "follow_owner": data.follow,
            "follow_assignee": new_holder_follows(kind),
            "created_by": ActorKind.USER.value,
            "created_run_id": created_run_id,
            "status_changed_at": now_utc(),
        }
        if ticket_id is not None:
            values["id"] = ticket_id
        ticket = await self.repo.create(values)
        created = await self._event(
            ticket,
            actor,
            TicketEventKind.CREATED,
            {"status": status, **holder_fields("to", kind, holder)},
        )
        if data.feedback_lane is not None:
            # Born in a built-in lane: handed to the administration, which is told.
            await self._announce_assignment(ticket, actor, event_id=created.id)
        if data.after:
            await self._order(ticket, actor, data.after)
        logger.info(
            "workboard_ticket_created",
            ticket_id=str(ticket.id),
            owner_id=str(actor.id),
            assignee_kind=kind,
            has_parent=data.parent_id is not None,
        )
        return ticket

    async def _check_parent(self, actor: User, parent_id: UUID) -> WorkboardTicket:
        """Refuse a parent that is not the caller's, or already a child.

        Args:
            actor: The caller.
            parent_id: The proposed parent.

        Returns:
            The parent — a step is born in its lane.

        Raises:
            ValidationError: Not owned, already a child, or at its cap.
            ResourceNotFoundError: Unknown or invisible.
        """
        parent = await self._visible_or_404(parent_id, actor.id)
        if parent.owner_user_id != actor.id:
            raise_invalid_input(WorkboardError.PARENT_NOT_OWNED.value)
        if parent.parent_id is not None:
            raise_invalid_input(WorkboardError.DEPTH_EXCEEDED.value)
        if await self.repo.count_children(parent.id) >= settings.workboard_max_children_per_ticket:
            raise_invalid_input(WorkboardError.TOO_MANY_CHILDREN.value)
        return parent

    # ------------------------------------------------------------------ reads

    async def get(self, actor: User, ticket_id: UUID) -> TicketBundle:
        """One ticket with its children, its thread and its history.

        Args:
            actor: The reader.
            ticket_id: The ticket.

        Returns:
            The bundle.

        Raises:
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(ticket_id, actor.id)
        return TicketBundle(
            ticket=ticket,
            children=await self.repo.list_children(ticket.id),
            comments=await self.repo.list_comments(ticket.id),
            events=await self.repo.list_events(ticket.id),
        )

    async def board(
        self, actor: User, filters: BoardFilters, *, limit: int, offset: int
    ) -> tuple[list[WorkboardTicket], int, dict[str, int]]:
        """One page of the board, its exact total, and its column counts.

        Args:
            actor: The reader.
            filters: What they asked for.
            limit: Page size.
            offset: Page offset.

        Returns:
            The rows, the total and one exact count per column.
        """
        rows, total = await self.repo.list_board(actor.id, filters, limit=limit, offset=offset)
        return rows, total, await self.repo.counts_by_status(actor.id, filters)

    async def needs_me(
        self,
        actor: User,
        *,
        limit: int,
        offset: int,
        criteria: DisplayQuery | None = None,
    ) -> tuple[list[WorkboardTicket], int]:
        """Tickets waiting on this account, plus the late ones on its board.

        Args:
            actor: The reader.
            limit: Page size.
            offset: Page offset.

        Returns:
            The page and the exact total.
        """
        return await self.repo.needs_me(
            actor.id, now_utc(), limit=limit, offset=offset, criteria=criteria
        )

    async def summary(self, actor: User) -> BoardSummary:
        """The board at a glance, with the caps this instance enforces (lot 18).

        Args:
            actor: The reader.

        Returns:
            Every figure an aggregate over its whole set, the caps published.
        """
        lanes = await self.categories.lanes(actor, BoardFilters())
        return await build_board_summary(self.repo, lanes, actor.id, now_utc())

    # ----------------------------------------------------------------- update

    async def update(self, actor: User, ticket_id: UUID, data: TicketUpdate) -> WorkboardTicket:
        """Apply a partial update under the caller's rights.

        Args:
            actor: The caller.
            ticket_id: The ticket.
            data: What to change; absent means unchanged.

        Returns:
            The updated row, not yet committed.

        Raises:
            ValidationError: A bound, a right, or an assignment rule.
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(
            ticket_id, actor.id, for_update=True, prospective_holder=data.assignee_user_id
        )
        is_owner = ticket.owner_user_id == actor.id

        previous_words = (ticket.title, ticket.description)
        set_words(ticket, data, is_owner=is_owner)
        if previous_words != (ticket.title, ticket.description):
            await withdraw_source(self.db, ticket.id)
        set_run_choices(ticket, data, is_owner=is_owner)
        for change in (set_priority(ticket, data), set_dates(ticket, data)):
            if change is not None:
                await self._event(ticket, actor, *change)
        holder_named = data.assignee is not None or data.assignee_user_id is not None
        await self._file(
            ticket,
            actor,
            Filing(data.category_id, data.clear_category, data.feedback_lane),
            holder_named=holder_named,
            follows=data.follow,
        )

        if holder_named:
            # A ticket that leaves a built-in lane here is handed over below,
            # never left in the administration's hands: it carries no question
            # to refuse (entering the lane dropped it, and nothing runs a
            # ticket the administration holds).
            answer = await self._answer_on_the_ticket(ticket, actor, data)
            if answer is not Answer.REFUSE:
                await self._reassign(
                    ticket,
                    actor,
                    data.assignee,
                    data.assignee_user_id,
                    reason=answer.value if answer is not None else None,
                )
        if data.status is not None and data.status != ticket.status:
            await self._transition(ticket, actor, valid_status(data.status))
        if (followed := set_follow(ticket, data, is_owner=is_owner)) is not None:
            await self._event(ticket, actor, *followed)
        if data.after is not None:
            await self._order(ticket, actor, data.after)
        return ticket

    async def _file(
        self,
        ticket: WorkboardTicket,
        actor: User,
        filing: Filing,
        *,
        holder_named: bool = False,
        follows: bool | None = None,
    ) -> None:
        """File the ticket where the write says, and move its holder with a built-in lane.

        A category leaves no history entry, like the mode: it is how the owner
        reads their board and changes nothing about the work. A built-in lane
        changes who holds the ticket, and that is said (``feedback_lanes``).

        Args:
            ticket: The row, locked.
            actor: The caller.
            filing: Where the write files it; nothing named changes nothing.
            holder_named: Whether the same write names who holds it.
            follows: The caller's own follow flag, when the write sets it —
                ``set_follow`` then writes it, and ``update`` its history entry.

        Raises:
            ValidationError: A holder refiling the owner's ticket, a category
                that is not the owner's, or a holder named for a lane ticket.
        """
        move = lane_move(ticket.feedback_lane, filing, holder_named=holder_named)
        await self.categories.file(ticket, actor.id, filing)
        if move is LaneMove.ENTERS:
            end_lias_part(ticket)
            # Whoever files feedback is told what becomes of it, unless they
            # say otherwise in the same write. A flag the rule turns on is a
            # change like one asked for: the history says it.
            if follows is None and not ticket.follow_owner:
                ticket.follow_owner = True
                await self._event(ticket, actor, TicketEventKind.FOLLOW_CHANGED, {"to": True})
            await self._hold(ticket, actor, AssigneeKind.ADMIN.value, None)
        elif move is LaneMove.LEAVES and not holder_named:
            await self._hold(ticket, actor, AssigneeKind.HUMAN.value, None)

    async def _order(self, ticket: WorkboardTicket, actor: User, after: list[UUID]) -> None:
        """Replace what a ticket comes after — the owner's order, under the board's fence.

        Args:
            ticket: The following ticket, locked.
            actor: The caller.
            after: Every ticket it must now come after.

        Raises:
            ValidationError: A holder ordering it, a bound, or an order that loops.
        """
        events = await write_order(self.db, ticket, actor.id, after)
        if self.mutation_events is not None:
            self.mutation_events.extend(events)

    async def _answer_on_the_ticket(
        self, ticket: WorkboardTicket, actor: User, data: TicketUpdate
    ) -> Answer | None:
        """Read the person's answer when they hand a ticket LIA is waiting on back to LIA.

        The ticket is « à confirmer » and the owner hands it to LIA: their
        LATEST note since LIA's last run is the answer (lot 7). An approval
        keeps the draft on the ticket, marked approved, for the sweep to
        replay; a refusal cancels the ticket and leaves it with the person; an
        amendment clears the draft, and the notes reach the next brief.

        Args:
            ticket: The row, possibly not in that situation at all.
            actor: The caller.
            data: The update, possibly not a handover to LIA at all.

        Returns:
            The answer read, or None when the update is not that gesture —
            the caller then reassigns as it always did.

        Raises:
            ValidationError: No note to read, or the ticket has no runs left.
        """
        if ticket.status != TicketStatus.CONFIRMING.value or data.assignee != "lia":
            return None
        if not ticket.pending_action:
            # A ticket a person PARKED in « à confirmer » carries no question:
            # handing it to LIA is the ordinary handover.
            return None
        if ticket.owner_user_id != actor.id:
            # A peer handing it to LIA is refused further down, as it always was.
            return None
        notes = await self.repo.owner_notes_since(
            ticket.id, ticket.owner_user_id, since=ticket.last_run_at, limit=1
        )
        if not notes:
            raise_invalid_input(WorkboardError.ANSWER_REQUIRED.value)
        return await self._apply_answer(ticket, actor, notes[-1].body)

    async def _apply_answer(self, ticket: WorkboardTicket, actor: User, text: str) -> Answer:
        """Read what the person answered, and move the ticket accordingly.

        The ONE place the three verdicts become a column, so the comment door
        and the hand-over door cannot drift apart.

        Args:
            ticket: The ticket waiting on a confirmation.
            actor: The owner, who is the only one whose words count here.
            text: What they wrote.

        Returns:
            The verdict, for the caller to hand the ticket over on.

        Raises:
            ValidationError: The ticket has no runs left to spend.
        """
        answer = self.validate_answer(ticket, text)
        pending = ticket.pending_action or {}
        if answer is Answer.REFUSE:
            # « Terminé », not « Annulé » (which no longer exists): the ticket
            # is closed, and the history's ``reason`` says the person refused.
            await self._transition(ticket, actor, TicketStatus.DONE.value, reason=answer.value)
        else:
            await self._transition(ticket, actor, TicketStatus.TODO.value, reason=answer.value)
            if answer is Answer.APPROVE and pending:
                # A NEW dict (the JSONB rule): the transition cleared the column
                # and the approval is what the sweep replays.
                ticket.pending_action = {**pending, "approved": True}
            # A person's explicit answer is a FRESH run (the « run now » rule).
            ticket.run_attempts = 0
            ticket.run_not_before = None
        logger.info(
            "workboard_confirmation_answered", ticket_id=str(ticket.id), answer=answer.value
        )
        return answer

    async def _reassign(
        self,
        ticket: WorkboardTicket,
        actor: User,
        assignee: str | None,
        assignee_user_id: UUID | None,
        *,
        reason: str | None = None,
    ) -> None:
        """Hand the ticket to somebody else, under the caller's rights.

        Args:
            ticket: The row.
            actor: The caller.
            assignee: ``me`` | ``lia`` | None.
            assignee_user_id: A peer's id, or None.
            reason: Why, when the handover is the person's answer to a
                confirmation (``approve`` | ``amend``); the history shows it.

        Raises:
            ValidationError: A peer overreaching, or a cross-account delegation.
        """
        if ticket.owner_user_id != actor.id:
            # A holder may only hand the ticket BACK.
            if assignee == "lia":
                raise_invalid_input(WorkboardError.CROSS_ACCOUNT_DELEGATION.value)
            if assignee_user_id not in (None, ticket.owner_user_id):
                raise_invalid_input(WorkboardError.PEER_CANNOT_REASSIGN.value)
            kind, holder = AssigneeKind.HUMAN.value, None
        else:
            # LIA runs on the HOLDER's account. Delegating a ticket somebody
            # else holds would run the owner's instruction with that account's
            # tools — the same refusal as a peer delegating to their own LIA.
            if assignee == "lia" and ticket.assignee_user_id is not None:
                raise_invalid_input(WorkboardError.CROSS_ACCOUNT_DELEGATION.value)
            kind, holder = await self._resolve_assignment(
                ticket.owner_user_id, assignee, assignee_user_id
            )
        await self._hold(ticket, actor, kind, holder, reason=reason)

    async def _hold(
        self,
        ticket: WorkboardTicket,
        actor: User,
        kind: str,
        holder: UUID | None,
        *,
        reason: str | None = None,
    ) -> None:
        """Write who holds the ticket now — the ONE place a person's act changes it.

        Args:
            ticket: The row, locked.
            actor: Who decided it.
            kind: The new holder's kind (``AssigneeKind``).
            holder: The account that holds it, or None for the owner, LIA and
                the administration.
            reason: Why, when the history must tell a hand-over from an answer.
        """
        previous = (ticket.assignee_kind, ticket.assignee_user_id)
        await withdraw_source(self.db, ticket.id)
        ticket.assignee_kind, ticket.assignee_user_id = kind, holder
        # The next holder never inherits somebody else's subscription, and the
        # administration starts with one of its own (``new_holder_follows``).
        ticket.follow_assignee = new_holder_follows(kind)
        event = await self._event(
            ticket,
            actor,
            TicketEventKind.ASSIGNED,
            {
                **holder_fields("from", previous[0], previous[1]),
                **holder_fields("to", kind, holder),
                **({"reason": reason} if reason else {}),
            },
        )
        await self._announce_assignment(ticket, actor, event_id=event.id)

    async def _announce_assignment(
        self, ticket: WorkboardTicket, actor: User, *, event_id: UUID
    ) -> None:
        """Tell the new holder, because nothing else can.

        The follow flag cannot cover this one: nobody subscribes to a ticket
        they do not yet know they hold. It reaches the new holder alone — the
        person who handed it over already knows. The administration is a
        holder with several readers: every administrator is told.

        Sent through the seam (``domains/shared/proactive_sink``) and never by
        importing the dispatcher: ``agents`` imports this package, and the
        dispatcher imports ``agents``.

        COLLECTED here, for every caller: the screen and the chat alike send
        them after their commit (`dispatch_committed_ticket_notices`).
        Sending from here held the mutation fence — the accounts' ``users``
        rows FOR UPDATE — while the notice claimed its act on a connection of
        its own, which needs a share lock on the recipient's row: the request
        waited for a claim that waited for the request (production,
        2026-10-21). A reported delivery failure does not change the
        assignment.

        Args:
            ticket: The reassigned row.
            actor: Who reassigned it.
            event_id: The ASSIGNED event — the run the register row is filed under.
        """
        self.ticket_notices.extend(
            await collect_assignment_notices(self.db, ticket, actor.id, event_id)
        )

    async def _tell(
        self,
        ticket: WorkboardTicket,
        actor: User,
        event: WorkboardEvent,
        run_id: str,
        comment: str | None = None,
    ) -> None:
        """Collect what a person's act tells the other side of a ticket the administration holds.

        Nothing for any other ticket (``collect_act_notices``); sent by the
        caller after its commit, like a hand-over's notices.

        Args:
            ticket: The row, as the act leaves it.
            actor: Who acted.
            event: A column change, or a comment.
            run_id: The act's own row — the registers file the notice under it.
            comment: What was written, when the act is a comment.
        """
        self.ticket_notices.extend(
            await collect_act_notices(
                self.db, ticket, actor.id, event, run_id=run_id, comment=comment
            )
        )

    async def _transition(
        self,
        ticket: WorkboardTicket,
        actor: User | None,
        status: str,
        *,
        reason: str | None = None,
    ) -> None:
        """Move a ticket to another column, at the end of it.

        Leaving « à confirmer » drops the draft the ticket carried: whatever
        the destination, the question is no longer asked (lot 7). An approval
        is written back by the caller AFTER this, as a new dict.

        Args:
            ticket: The row.
            actor: The caller, or None when LIA moved it.
            status: The destination column.
            reason: Why, when the move is the person's answer to a
                confirmation (``approve`` | ``refuse`` | ``amend``).
        """
        previous = ticket.status
        ticket.status = status
        ticket.status_changed_at = now_utc()
        ticket.position = await self.repo.next_position(ticket.owner_user_id, status)
        if previous == TicketStatus.CONFIRMING.value:
            ticket.pending_action = None
        # A person putting the ticket back to work opens a new cycle of its
        # contract: every automatic pass is available again (lot 29b).
        if actor is not None and status == TicketStatus.TODO.value:
            ticket.contract_verdict = None
        moved = await self._event(
            ticket,
            actor,
            TicketEventKind.STATUS_CHANGED,
            {"from": previous, "to": status, **({"reason": reason} if reason else {})},
        )
        if actor is not None:
            await self._tell(ticket, actor, WorkboardEvent.STATUS_CHANGED, event_run_id(moved.id))

    async def move(
        self,
        actor: User,
        ticket_id: UUID,
        status: str,
        position: int,
        *,
        category_id: UUID | None = None,
        clear_category: bool = False,
        feedback_lane: str | None = None,
    ) -> WorkboardTicket:
        """The drag-and-drop write: a column, a place in it — and a lane.

        A drop in another lane refiles the ticket in the same write (the
        owner only); a drop that names no lane leaves it filed where it was.
        A built-in lane hands it to the administration, and a drop out of one
        gives it back to its owner.

        Positions belong to the OWNER's board, so a holder moving a ticket
        renumbers the OWNER's column, never one of their own.

        The consequence a client must respect: a peer's board carries tickets
        from several owners, so an index that means something there means
        nothing in any single owner's column. A peer changes a ticket's COLUMN;
        its rank inside that column is its owner's to arrange.

        Args:
            actor: The caller.
            ticket_id: The ticket.
            status: The destination column.
            position: Where in it, 0 first.
            category_id: The lane it lands in, or None to leave it.
            clear_category: Whether it lands in the unfiled lane.
            feedback_lane: The built-in lane it lands in, or None.

        Returns:
            The moved row, not yet committed.

        Raises:
            ValidationError: An unknown column, a holder refiling the owner's
                ticket, or a category that is not the owner's.
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(ticket_id, actor.id, for_update=True)
        status = valid_status(status)
        await self._file(ticket, actor, Filing(category_id, clear_category, feedback_lane))
        if ticket.status != status:
            await self._transition(ticket, actor, status)

        ids = [
            other
            for other in await self.repo.list_column_ids(ticket.owner_user_id, status)
            if other != ticket.id
        ]
        ids.insert(max(0, min(position, len(ids))), ticket.id)
        await self.repo.renumber_column(ticket.owner_user_id, status, ids)
        ticket.position = ids.index(ticket.id)
        return ticket

    async def run_now(self, actor: User, ticket_id: UUID) -> WorkboardTicket:
        """Offer a LIA-assigned ticket to the next sweep.

        Args:
            actor: The caller.
            ticket_id: The ticket.

        Returns:
            The armed row, not yet committed.

        Raises:
            ValidationError: Not assigned to LIA, or past the runs cap.
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(ticket_id, actor.id, for_update=True)
        if ticket.assignee_kind != AssigneeKind.LIA.value:
            raise_invalid_input(WorkboardError.RUN_NOW_REQUIRES_LIA.value)
        if ticket.run_count >= settings.workboard_max_runs_per_ticket:
            raise_invalid_input(WorkboardError.MAX_RUNS_REACHED.value)
        ticket.start_at = None
        ticket.run_not_before = None
        # A person's explicit ask is a FRESH run. Without this a ticket the
        # reaper released three times stays under the attempts cap for ever,
        # and « Lancer maintenant » would move it to todo and change nothing.
        ticket.run_attempts = 0
        ticket.contract_verdict = None
        if ticket.status != TicketStatus.TODO.value:
            await self._transition(ticket, actor, TicketStatus.TODO.value)
        logger.info("workboard_run_requested", ticket_id=str(ticket.id))
        return ticket

    #: Answer classification and run limit, published for the preparation of
    #: an answer and for both doors that take one (``answers``).
    validate_answer = staticmethod(validate_answer)

    def comment_answer(self, ticket: WorkboardTicket, actor: User, body: str) -> Answer | None:
        """Return the source comment consequence, refusing impossible delegation before a write."""
        return comment_answer(ticket, actor.id, body)

    #: A comment's own rule, published for the writes and for the confirmation
    #: that prepares one — the same pure rule as the ticket's other fields.
    clean_comment = staticmethod(clean_comment)

    async def comment(
        self, actor: User, ticket_id: UUID, data: CommentCreate, *, comment_id: UUID | None = None
    ) -> WorkboardComment:
        """Append a comment to a ticket.

        Args:
            actor: The caller.
            ticket_id: The ticket.
            data: The comment.

        Returns:
            The flushed row.

        Raises:
            ValidationError: Blank, or over the published bound.
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(ticket_id, actor.id, for_update=True)
        body = self.clean_comment(data.body)
        self.comment_answer(ticket, actor, body)
        comment = await self.repo.add_comment(
            ticket_id=ticket.id,
            author_kind=self._actor_kind(ticket, actor.id),
            author_user_id=actor.id,
            body=body,
            comment_id=comment_id,
        )
        await self._tell(ticket, actor, WorkboardEvent.COMMENTED, comment_run_id(comment.id), body)
        await self._answer_by_comment(ticket, actor, body)
        return comment

    async def _answer_by_comment(self, ticket: WorkboardTicket, actor: User, body: str) -> None:
        """A comment on a ticket LIA is waiting on IS the answer (2026-09-09).

        The person wrote what they think; asking them to hand the ticket back
        as well is a second gesture for one decision, and a ticket left in « à
        confirmer » with an answer already on it is the exact shape of work
        that never moves. So the comment classifies, moves the ticket, and
        hands it to LIA — for an approval and for an amendment alike, since
        both need LIA to run again. A refusal closes it and keeps it here.

        Silent by construction outside that situation: an ordinary comment on
        an ordinary ticket changes nothing.

        Args:
            ticket: The ticket just commented on.
            actor: Who commented.
            body: What they wrote.
        """
        if (
            ticket.status != TicketStatus.CONFIRMING.value
            or not ticket.pending_action
            or ticket.owner_user_id != actor.id
        ):
            return
        answer = await self._apply_answer(ticket, actor, body)
        if answer is not Answer.REFUSE:
            await self._reassign(ticket, actor, "lia", None, reason=answer.value)

    async def deletable(self, actor: User, ticket_id: UUID) -> tuple[WorkboardTicket, int]:
        """The ticket, once the caller is allowed to delete it, and its steps.

        Shared by the deletion and by the chat tool that ASKS before deleting:
        a person must be refused before being handed a confirmation card they
        could only ever have refused — and the rule must live once.

        Args:
            actor: The caller.
            ticket_id: The ticket.

        Returns:
            The row and how many steps hang off it.

        Raises:
            ValidationError: A holder trying to delete somebody else's ticket.
            ResourceNotFoundError: Unknown or not on their board.
        """
        ticket = await self._visible_or_404(ticket_id, actor.id)
        if ticket.owner_user_id != actor.id:
            raise_invalid_input(WorkboardError.PEER_CANNOT_DELETE.value)
        return ticket, await self.repo.count_children(ticket.id)

    async def delete(self, actor: User, ticket_id: UUID) -> int:
        """Delete a ticket and its children — the owner only.

        Args:
            actor: The caller.
            ticket_id: The ticket.

        Returns:
            How many rows go, the ticket included, so the confirmation can say
            what it takes rather than implying one.

        Raises:
            ValidationError: A holder trying to delete somebody else's ticket.
            ResourceNotFoundError: Unknown or not on their board.
        """
        await self._visible_or_404(ticket_id, actor.id, for_update=True)
        ticket, children = await self.deletable(actor, ticket_id)
        await withdraw_source(self.db, ticket.id)
        await self.repo.delete(ticket)
        logger.info("workboard_ticket_deleted", ticket_id=str(ticket.id), children=children)
        return children + 1

    async def release_pair(self, user_a: UUID, user_b: UUID) -> list[WorkboardTicket]:
        """Hand back every ticket the two accounts share, both directions.

        Called when a connection is removed or blocked. The PAIR is the
        connection — ``peer_connections`` holds one row per pair for life — so
        no ticket stores a connection id to go stale.

        Args:
            user_a: One side.
            user_b: The other side.

        Returns:
            The tickets released, not yet committed.
        """
        released: list[WorkboardTicket] = []
        for owner_id, holder_id in ((user_a, user_b), (user_b, user_a)):
            for ticket in await self.repo.list_held_between(owner_id, holder_id):
                await withdraw_source(self.db, ticket.id)
                ticket.assignee_kind = AssigneeKind.HUMAN.value
                ticket.assignee_user_id = None
                ticket.follow_assignee = False
                await self._event(
                    ticket,
                    None,
                    TicketEventKind.ASSIGNED,
                    {
                        **holder_fields("from", AssigneeKind.HUMAN.value, holder_id),
                        **holder_fields("to", AssigneeKind.HUMAN.value, None),
                        "reason": "connection_removed",
                    },
                )
                released.append(ticket)
        if released:
            logger.info("workboard_tickets_released", tickets=len(released))
        return released

    async def resolve_reference(self, user_id: UUID, reference: str) -> WorkboardTicket:
        """A ticket named by id, or by a UNIQUE folded title.

        Ambiguity is refused rather than guessed at: a false positive hands one
        ticket's fate to a question about another (ADR-269's rule about the
        debrief directory, applied to a board).

        Args:
            user_id: The caller.
            reference: An id, or what they called the ticket.

        Returns:
            The one ticket it names.

        Raises:
            ValidationError: Several tickets carry that title.
            ResourceNotFoundError: None does, or the id is not theirs.
        """
        try:
            ticket_id = UUID(reference)
        except ValueError:
            ticket_id = None
        if ticket_id is not None:
            # A well-formed id that names nothing visible is a 404, never a
            # title search: falling back would tell a stranger an id exists.
            return await self._visible_or_404(ticket_id, user_id)

        matches = await self.repo.find_by_title(user_id, reference)
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise_not_found_or_unauthorized("ticket")
        raise_invalid_input(WorkboardError.AMBIGUOUS_REFERENCE.value)
