"""What a board read ASKS for, as statements nobody has executed yet (ADR-276).

Extracted from the repository when it crossed its size cap, and the cut is not
arbitrary: everything here is a pure ``select(...)`` — no session, no clock of
its own beyond ``now_utc`` — so it can be read, and tested, as a value. The
repository keeps what needs a session.

Two properties the extraction preserves, because they are the whole reason
these statements are shared rather than written per call site:

- **one visibility predicate**, applied by every read of the BOARD: a ticket is
  on U's board iff U owns it, holds it, or administers the instance while the
  administration holds it — and a second spelling would let one screen show
  what another hides. What describes the person, or speaks to them unasked,
  reads a narrower sight (:func:`personal_predicate`); which module reads which
  is declared (``ticket_sights``);
- **one priority ranking**, read by the board's ordering AND by the heartbeat's
  nudge query — two copies would let them disagree about what matters most, and
  only one of the two is on screen for anyone to notice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, case, literal, not_, or_, select

from src.core.sql_search import LIKE_ESCAPE, escape_like
from src.domains.users.administrators import is_active_administrator
from src.domains.workboard.constants import (
    CLOSED_STATUSES,
    AssigneeKind,
    TicketPriority,
    TicketStatus,
)
from src.domains.workboard.models import WorkboardTicket

#: Which holder a reader asked for. ``me`` covers both spellings of « I hold
#: it » — see :func:`apply_assignee`.
AssigneeFilter = Literal["me", "lia", "peer", "all"]

#: How a page comes back ordered.
SortKey = Literal["position", "priority", "due", "updated", "created"]

_PRIORITY_RANK: Final[dict[str, int]] = {
    TicketPriority.URGENT.value: 0,
    TicketPriority.HIGH.value: 1,
    TicketPriority.MEDIUM.value: 2,
    TicketPriority.LOW.value: 3,
}


#: The administration's kind as a SQL literal (see :func:`held_by_administration`).
_ADMINISTRATION: Final = literal(AssigneeKind.ADMIN.value, literal_execute=True)


def priority_rank() -> ColumnElement[int]:
    """The priority column as a sortable rank.

    Written once and read by both the board's ordering and the heartbeat's
    nudge query: a second copy would let the two disagree about which ticket
    matters most, and only one of them is on screen for anyone to notice.

    Returns:
        A SQL expression ranking urgent first and an unknown value last.
    """
    return case(_PRIORITY_RANK, value=WorkboardTicket.priority, else_=len(_PRIORITY_RANK))


@dataclass(frozen=True)
class BoardFilters:
    """What a board read asks for. The defaults read the whole board.

    Attributes:
        statuses: Columns to keep; None means every column.
        assignee: ``me`` (I hold it), ``lia``, ``peer`` (somebody else holds
            it), or ``all``.
        priorities: Priorities to keep; None means all four.
        overdue: Only tickets past their due date and still open.
        due_before: Only tickets due at or before this instant.
        query: Case-insensitive fragment of the title — the board's own search
            box, whose contract says so.
        words: Case-insensitive words that must ALL appear, each in the title
            or the description, in any order — the assistant's search, read
            from what a plan wrote with :func:`search_words`.
        include_closed_before: Hide closed tickets that closed BEFORE this
            instant. Never hides an open ticket, however old.
        sort: Which order the page comes back in.
        categories: Lanes to keep, by category id; None means every lane.
        uncategorized: Also keep the tickets filed under nothing. With
            ``categories`` it WIDENS the set — see :func:`apply_category`.
        feedback_lanes: Built-in lanes to keep (``FeedbackLane`` values); it
            widens the set the same way.
    """

    statuses: tuple[str, ...] | None = None
    assignee: AssigneeFilter = "all"
    priorities: tuple[str, ...] | None = None
    overdue: bool = False
    due_before: datetime | None = None
    query: str | None = None
    words: tuple[str, ...] | None = None
    include_closed_before: datetime | None = None
    sort: SortKey = "position"
    categories: tuple[UUID, ...] | None = None
    uncategorized: bool = False
    feedback_lanes: tuple[str, ...] | None = None


#: Characters that surround a word without belonging to it: sentence punctuation,
#: quotes and brackets as the six languages write them, and an edge hyphen. A
#: sign that is part of a word stays: « 100% » searched as « 100 » would also
#: find « Budget 1000 euros ».
_AROUND_A_WORD: Final = ".,;:!?…\"'«»“”„‘’()[]{}-"


def search_words(text: str) -> tuple[str, ...]:
    """The words a search asks for, in the order they were written.

    A one-shot plan writes a request's KEYWORDS (« t-shirt voile »), never a
    phrase a title holds contiguously, and it cannot try again on an empty
    page (ADR-390 qualification, E07): each word is asked on its own. The
    punctuation around a word is not part of it, its inner hyphen and
    apostrophe are; a single character carries nothing to search for; a
    repeated word is asked once.

    Args:
        text: What was written.

    Returns:
        The words, possibly none.
    """
    words: dict[str, str] = {}
    for written in text.split():
        word = written.strip(_AROUND_A_WORD)
        if len(word) > 1:
            words.setdefault(word.casefold(), word)
    return tuple(words.values())


def mentions_word(word: str) -> ColumnElement[bool]:
    """A ticket mentions a word when its title or its description contains it.

    Case-insensitive and literal: the word is a needle, its ``%`` and ``_``
    ordinary characters (``core.sql_search``).

    Args:
        word: One word of a search.

    Returns:
        The predicate.
    """
    needle = f"%{escape_like(word)}%"
    return or_(
        WorkboardTicket.title.ilike(needle, escape=LIKE_ESCAPE),
        WorkboardTicket.description.ilike(needle, escape=LIKE_ESCAPE),
    )


def personal_predicate(user_id: UUID) -> ColumnElement[bool]:
    """A ticket is this person's own iff they own it or hold it in their own name.

    The sight of everything that describes the person or speaks to them unasked
    — their portrait, the proactive discussions, the heartbeat, « needs me » —
    and never the board's: what other accounts file in a built-in lane is on an
    administrator's board, and stays out of their own assistant (owner,
    2026-12-22).

    Args:
        user_id: The person.

    Returns:
        The predicate.
    """
    return or_(
        WorkboardTicket.owner_user_id == user_id,
        WorkboardTicket.assignee_user_id == user_id,
    )


def held_by_administration(user_id: UUID) -> ColumnElement[bool]:
    """A ticket the administration holds, for a reader who administers the instance.

    The role is read by the statement itself, at every read: an account that
    loses it stops reading at once, with nothing to catch up. The kind is
    written into the statement as a LITERAL, never bound: PostgreSQL serves
    this arm from its partial index (``ix_workboard_tickets_admin_held``)
    only when it can prove the index's own predicate from the query's text,
    which a parameter does not allow once the plan is generic.

    Args:
        user_id: The reader.

    Returns:
        The predicate; false for every reader who is not an active administrator.
    """
    return and_(
        WorkboardTicket.assignee_kind == _ADMINISTRATION,
        is_active_administrator(user_id),
    )


def visible_predicate(user_id: UUID) -> ColumnElement[bool]:
    """A ticket is on this user's BOARD iff it is their own, or theirs to read as an administrator.

    Args:
        user_id: Whose board.

    Returns:
        The predicate every read of the board applies.
    """
    return or_(personal_predicate(user_id), held_by_administration(user_id))


def unfiled() -> ColumnElement[bool]:
    """A ticket filed NOWHERE: under no category and in no built-in lane.

    ONE spelling, read by the filter and by whoever counts the unfiled lane: a
    ticket of a built-in lane has no category either, and a ``category_id IS
    NULL`` alone would count it in two lanes.

    Returns:
        The predicate.
    """
    return and_(WorkboardTicket.category_id.is_(None), WorkboardTicket.feedback_lane.is_(None))


def apply_assignee(
    stmt: Select[tuple[WorkboardTicket]], user_id: UUID, assignee: AssigneeFilter
) -> Select[tuple[WorkboardTicket]]:
    """Narrow by who holds the ticket.

    ``me`` accepts both spellings of « I hold it »: my own id, and the NULL
    that means the owner does — a board where nothing was ever handed over
    stores NULL everywhere, and reading only the id would return nothing.
    ``peer`` is its complement among the held tickets: somebody else, never
    the reader.

    The KIND is read before that NULL: a ticket the administration holds stores
    no account either. It is « mine » for an administrator — the role is theirs
    — and « somebody else's » for everyone else, its owner included.

    Args:
        stmt: The statement to narrow.
        user_id: The reader.
        assignee: Which holder the reader asked for.

    Returns:
        The narrowed statement.
    """
    if assignee == "me":
        return stmt.where(
            or_(
                and_(
                    WorkboardTicket.assignee_kind == AssigneeKind.HUMAN.value,
                    or_(
                        WorkboardTicket.assignee_user_id == user_id,
                        and_(
                            WorkboardTicket.assignee_user_id.is_(None),
                            WorkboardTicket.owner_user_id == user_id,
                        ),
                    ),
                ),
                held_by_administration(user_id),
            )
        )
    if assignee == "lia":
        return stmt.where(WorkboardTicket.assignee_kind == AssigneeKind.LIA.value)
    if assignee == "peer":
        # « Somebody ELSE holds it », and the reader is not somebody else. A
        # peer reads their own board too, and every ticket they hold carries
        # THEIR id here — so « held by anybody » handed them their own work
        # under a label saying a connection holds it, and « me » returned the
        # same rows. The two sides of the control are disjoint by shape.
        return stmt.where(
            or_(
                and_(
                    WorkboardTicket.assignee_user_id.is_not(None),
                    WorkboardTicket.assignee_user_id != user_id,
                ),
                and_(
                    WorkboardTicket.assignee_kind == AssigneeKind.ADMIN.value,
                    not_(is_active_administrator(user_id)),
                ),
            )
        )
    return stmt


def apply_category(
    stmt: Select[tuple[WorkboardTicket]], filters: BoardFilters
) -> Select[tuple[WorkboardTicket]]:
    """Narrow to the lanes the reader asked for.

    The halves of the filter are a UNION: « Home, and what is not filed yet »
    keeps both, where an AND would match nothing — a category id is never NULL
    — and say so to nobody. A built-in lane is a third half of the same kind.

    Args:
        stmt: The statement to narrow.
        filters: What the reader asked for.

    Returns:
        The narrowed statement, or the same one when no lane was named.
    """
    wanted: list[ColumnElement[bool]] = []
    if filters.categories:
        wanted.append(WorkboardTicket.category_id.in_(filters.categories))
    if filters.uncategorized:
        wanted.append(unfiled())
    if filters.feedback_lanes:
        wanted.append(WorkboardTicket.feedback_lane.in_(filters.feedback_lanes))
    return stmt.where(or_(*wanted)) if wanted else stmt


def waits_on(user_id: UUID) -> ColumnElement[bool]:
    """A run stopped and is waiting for THIS account: a question, or an action to confirm.

    The kind is read before the NULL that means « the owner holds it »: a ticket
    the administration holds waits on the administration, never on its author.

    Args:
        user_id: The reader.

    Returns:
        The clause, for the « needs me » set and for whoever says WHY a ticket is in it.
    """
    return and_(
        WorkboardTicket.status.in_((TicketStatus.WAITING.value, TicketStatus.CONFIRMING.value)),
        or_(
            WorkboardTicket.assignee_user_id == user_id,
            and_(
                WorkboardTicket.assignee_user_id.is_(None),
                WorkboardTicket.owner_user_id == user_id,
                WorkboardTicket.assignee_kind != AssigneeKind.ADMIN.value,
            ),
        ),
    )


def is_late(now: datetime) -> ColumnElement[bool]:
    """An open ticket past its due date.

    Args:
        now: The instant lateness is judged against.

    Returns:
        The clause, for the « needs me » set and for whoever says WHY a ticket is in it.
    """
    return and_(
        WorkboardTicket.due_at < now,
        WorkboardTicket.status.not_in(tuple(sorted(CLOSED_STATUSES))),
    )


def needs_me_stmt(user_id: UUID, now: datetime) -> Select[tuple[UUID]]:
    """The « needs me » set, as a statement its tests can read.

    Two situations, and only two: a run stopped and is waiting for THIS
    account — a question, or an action to confirm (lot 7) — or a ticket of
    theirs is late. Each has ONE spelling (:func:`waits_on`, :func:`is_late`).

    The person's OWN tickets (:func:`personal_predicate`): the set feeds the hub
    badge, the briefing, the radio and a routine's condition, and what another
    account filed in a built-in lane is no administrator's errand there.

    Args:
        user_id: The reader.
        now: The instant lateness is judged against.

    Returns:
        The id statement carrying the predicate.
    """
    return select(WorkboardTicket.id).where(
        and_(personal_predicate(user_id), or_(waits_on(user_id), is_late(now)))
    )


__all__ = [
    "AssigneeFilter",
    "BoardFilters",
    "SortKey",
    "apply_assignee",
    "apply_category",
    "held_by_administration",
    "is_late",
    "needs_me_stmt",
    "personal_predicate",
    "priority_rank",
    "unfiled",
    "visible_predicate",
    "waits_on",
]
