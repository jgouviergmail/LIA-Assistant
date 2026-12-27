"""Vocabulary of the workboard, declared once (ADR-276).

Every string another module compares against lives here: the seven columns in
their display order, the priorities, who a ticket is assigned to, who acts on
it, what an event records, how a run ended, and the stable error codes the API
returns.

Two rules this module exists to enforce:

- **the column order is DERIVED from the enum**, never re-listed. A second list
  is a second authority, and the one that drifts is always the one nobody
  looks at (the ``DOMAIN_REGISTRY`` doctrine applied to a small vocabulary);
- **an error is a CODE, never a sentence.** The frontend maps these to the six
  locales (the peers precedent); a translated string in a payload would be
  right in one language and wrong in five.
"""

from __future__ import annotations

from enum import Enum, StrEnum
from typing import Final


class TicketStatus(str, Enum):
    """The columns of the board. Enum order IS column order."""

    IDEA = "idea"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    #: LIA built a draft it may not run unattended; the person confirms it on
    #: the ticket (lot 7). The board draws this column only while it holds one.
    CONFIRMING = "confirming"
    VALIDATING = "validating"
    DONE = "done"


#: Display order of the columns, derived so it cannot diverge from the enum.
STATUS_ORDER: Final[tuple[str, ...]] = tuple(status.value for status in TicketStatus)

#: What each column means (docs/technical/WORKBOARD.md), told to every model that
#: names one — a column a model cannot read the meaning of is chosen blind
#: (ADR-184 amendment 2026-12-13). Its keys are the enum, test-held.
TICKET_STATUS_MEANINGS: Final[dict[TicketStatus, str]] = {
    TicketStatus.IDEA: "noted, not committed: LIA never runs it",
    TicketStatus.TODO: "ready to be taken",
    TicketStatus.IN_PROGRESS: "under way, by a person or by LIA",
    TicketStatus.WAITING: "stopped, waiting for the person's decision",
    TicketStatus.CONFIRMING: "LIA built an act it cannot carry out alone, waiting for its approval",
    TicketStatus.VALIDATING: "LIA delivered its result, waiting to be validated",
    TicketStatus.DONE: "finished, a refusal included",
}


def ticket_columns_line() -> str:
    """Each column and its meaning, in display order (``code (meaning), …``)."""
    return ", ".join(
        f"{status.value} ({TICKET_STATUS_MEANINGS[status]})" for status in TicketStatus
    )


#: The word an out-of-turn run stamps its archived rows with
#: (:class:`~src.domains.agents.api.run_origin.RunOrigin.kind`), and therefore
#: the JSON key the retention sweep reads them back by. Declared once: a stamp
#: written under one spelling and purged under another leaves rows nothing ever
#: removes, and nothing would ever say so.
RUN_ORIGIN_KIND: Final[str] = "workboard"

#: The proactive task type every ticket notification carries. It is the key
#: ``ProactiveMessages._TITLES`` is looked up by AND the suffix the frontend
#: prefix-matches (``proactive_workboard``), and TWO surfaces send them — the
#: sweep and the service that hands a ticket over — so it is spelled once.
NOTIFICATION_TASK_TYPE: Final[str] = "workboard"
#: The run a notification names when NO run caused it: the ticket EVENT that
#: did (a handover, a column change). A row the registers can join, never a
#: placeholder.
RUN_ID_TICKET_EVENT_PREFIX = "ticket-event:"
#: The same for a COMMENT, which is a row of its own and no ticket event.
RUN_ID_TICKET_COMMENT_PREFIX = "ticket-comment:"
#: How long a run id a ticket's rows keep may be: the width of the registers'
#: own join key (``effects/models.py``), so a reference kept here is one they
#: can hold. Whoever hands a ticket a run reads this bound, never the number.
RUN_ID_MAX_CHARS: Final[int] = 100

#: Statuses that end a ticket's life — ONE, since 2026-09-09. « Annulé » was
#: dropped on the owner's arbitration: a board is read across, and a column
#: that only ever holds abandoned work costs the same width as one that holds
#: live work. What was cancelled is finished — the history says WHY (the
#: ``reason`` on the status event), which is where a motive belongs.
#:
#: Two consequences hang off this set: the board hides such tickets past the
#: reader's « closed older than N days » filter, and the retention sweep (lot 2)
#: removes the hidden run transcripts of a ticket closed for longer than the
#: retention window.
CLOSED_STATUSES: Final[frozenset[str]] = frozenset({TicketStatus.DONE.value})

#: Statuses a ticket can be in while it still has a future — the complement of
#: :data:`CLOSED_STATUSES`, derived rather than re-listed.
OPEN_STATUSES: Final[frozenset[str]] = frozenset(STATUS_ORDER) - CLOSED_STATUSES


class TicketPriority(str, Enum):
    """Four levels, matching the frontend's ``priorityTone`` families."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class FeedbackLane(StrEnum):
    """The two built-in lanes of every board, in the order the board draws them.

    A lane is a MARK on the ticket, never a category of each account (owner,
    2026-12-22): an administrator reads one « Bugs » lane for the whole
    instance, and nothing is created account by account. A lane has no stored
    name — the six locales name it.
    """

    IDEAS = "ideas"
    BUGS = "bugs"


class AssigneeKind(str, Enum):
    """Who holds the ticket: a person's own hands, that person's LIA (D7), or the administration.

    The pair ``(kind, assignee_user_id)`` covers every case with no branch on
    « whose LIA »: a run always executes on ``assignee_user_id``'s account,
    quota, language and conversation.

    ``admin`` is a ROLE, never an account (2026-12-23): a ticket filed in a
    built-in lane is held by whoever administers the instance when it is read,
    so ``assignee_user_id`` stays NULL and nothing dangles when one of them
    leaves. Every reader of « NULL means the owner holds it » reads the kind
    first.
    """

    HUMAN = "human"
    LIA = "lia"
    ADMIN = "admin"


class ActorKind(str, Enum):
    """Who did something on a ticket, as the event log and the comments say."""

    USER = "user"
    LIA = "lia"
    PEER = "peer"
    #: An administrator acting on a ticket the administration holds — never on
    #: their own ticket, where they are ``user`` like any owner.
    ADMIN = "admin"


class TicketEventKind(str, Enum):
    """What a ticket event records.

    The event log holds what HUMANS did. What LIA did is also in the three
    ADR-263 registers, under the run's own id — the two records never add up
    and are never joined.
    """

    CREATED = "created"
    STATUS_CHANGED = "status_changed"
    ASSIGNED = "assigned"
    PRIORITY_CHANGED = "priority_changed"
    DATES_CHANGED = "dates_changed"
    RUN_STARTED = "run_started"
    RUN_FINISHED = "run_finished"
    FOLLOW_CHANGED = "follow_changed"
    #: The ticket now comes after another one, or no longer does (lot 29a). On
    #: the FOLLOWING ticket, whose wait changes: ``predecessor_id``, and for a
    #: removal its ``reason`` (``removed`` by the owner, ``deleted`` with it).
    LINK_ADDED = "link_added"
    LINK_REMOVED = "link_removed"


class RunOutcome(str, Enum):
    """How the last run of a ticket ended.

    ``skipped_quota`` and ``skipped_busy`` are deliberately NOT failures: a
    quota refusal is not a generation failure, and a run that stood aside for
    a live conversation did nothing wrong (ADR-272's logging rule).
    ``confirming`` is a run that built an action it may not perform alone and
    put it on the ticket for the person to confirm (lot 7).
    """

    SUCCESS = "success"
    WAITING = "waiting"
    CONFIRMING = "confirming"
    FAILED = "failed"
    SKIPPED_QUOTA = "skipped_quota"
    SKIPPED_BUSY = "skipped_busy"


class RunError(str, Enum):
    """Why a run ended without an answer, as a stable code.

    Stored in ``last_run_error`` beside a bounded technical message, and
    resolved to a sentence by the frontend locales — the same doctrine as
    :class:`WorkboardError`, for a different family: these describe a RUN that
    failed, not a request the API refused.
    """

    ASSIGNEE_INACTIVE = "workboard_assignee_inactive"
    EMPTY_ANSWER = "workboard_empty_answer"
    RUN_FAILED = "workboard_run_failed"
    # The reaper released a claim a dead worker held: nobody observed how
    # that run ended, and a card must say THAT rather than repeat the
    # previous run's message under a fresh « failed ».
    RUN_REAPED = "workboard_run_reaped"


class WorkboardError(str, Enum):
    """Stable machine codes of every refusal on the ``/workboard`` surface.

    These are translation keys: renaming one silently breaks six locales at
    once, which is why ``test_error_codes_contract`` pins the whole set.
    """

    PEERS_DISABLED = "workboard_peers_disabled"
    TITLE_REQUIRED = "workboard_title_required"
    TITLE_TOO_LONG = "workboard_title_too_long"
    DESCRIPTION_TOO_LONG = "workboard_description_too_long"
    COMMENT_REQUIRED = "workboard_comment_required"
    COMMENT_TOO_LONG = "workboard_comment_too_long"
    DEPTH_EXCEEDED = "workboard_depth_exceeded"
    PARENT_NOT_OWNED = "workboard_parent_not_owned"
    TOO_MANY_TICKETS = "workboard_too_many_tickets"
    TOO_MANY_CHILDREN = "workboard_too_many_children"
    ASSIGNEE_NOT_CONNECTED = "workboard_assignee_not_connected"
    CROSS_ACCOUNT_DELEGATION = "workboard_cross_account_delegation"
    PEER_CANNOT_DELETE = "workboard_peer_cannot_delete"
    PEER_CANNOT_EDIT_FIELD = "workboard_peer_cannot_edit_field"
    PEER_CANNOT_REASSIGN = "workboard_peer_cannot_reassign"
    RUN_NOW_REQUIRES_LIA = "workboard_run_now_requires_lia"
    # Handing a ticket LIA is waiting on back to LIA without a word: the
    # answer IS the comment, and running without one would only ask again.
    ANSWER_REQUIRED = "workboard_answer_required"
    MAX_RUNS_REACHED = "workboard_max_runs_reached"
    STATUS_INVALID = "workboard_status_invalid"
    PRIORITY_INVALID = "workboard_priority_invalid"
    DATES_INVERTED = "workboard_dates_inverted"
    AMBIGUOUS_REFERENCE = "workboard_ambiguous_reference"
    # Categories (2026-11-11): the account's own lanes. A name is an identity
    # (folded), so « taken » is about what it FOLDS to, never its spelling.
    CATEGORY_NAME_REQUIRED = "workboard_category_name_required"
    CATEGORY_NAME_TOO_LONG = "workboard_category_name_too_long"
    CATEGORY_NAME_TAKEN = "workboard_category_name_taken"
    TOO_MANY_CATEGORIES = "workboard_too_many_categories"
    # Filing a ticket under a category that is not the owner's own — deleted
    # a moment ago, somebody else's, or a name the chat made up.
    CATEGORY_UNKNOWN = "workboard_category_unknown"
    # « Comes after » (lot 29a): an order between two tickets of ONE board. A
    # ticket that is not the owner's — another board's, deleted, invented — is
    # unknown, the same answer for each so an id cannot be probed; an order that
    # would bring the ticket back to itself is a loop.
    LINK_UNKNOWN = "workboard_link_unknown"
    LINK_CYCLE = "workboard_link_cycle"
    TOO_MANY_PREDECESSORS = "workboard_too_many_predecessors"
    # The contract « Terminé quand… » (lot 29b): its two published bounds.
    DONE_WHEN_TOO_LONG = "workboard_done_when_too_long"
    TOO_MANY_CRITERIA = "workboard_too_many_criteria"
    # A ticket of a built-in lane is held by the administration (2026-12-23):
    # handing it to LIA or to a person while it stays there is refused — its
    # owner takes it out of the lane first.
    LANE_HOLDER_FIXED = "workboard_lane_holder_fixed"
