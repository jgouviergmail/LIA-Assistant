"""Workboard models (ADR-276).

One row per ticket, shared by its owner and its assignee (D7/D8): the board of
user U is « owner = U or assignee = U ». Comments and an append-only event log
hang off a ticket and die with it. A category — one lane of the board — hangs
off its OWNER, and a ticket outlives the category it was filed under.

Three shapes are load-bearing and are asserted by ``test_models.py``:

- **A NULL assignee means « the owner holds it », and the FK is SET NULL.**
  Four paths hard-delete a ``users`` row and only one of them runs the account
  purge (the demo purge; the unverified-account cleanup, the admin hard delete
  and the GDPR delete do not). CASCADE would destroy the OWNER's ticket when
  their peer leaves; RESTRICT would block the three paths that never release.
  SET NULL hands the ticket back to its owner on every path there is and every
  path there will be. The purge still releases EXPLICITLY, because account
  deletion SCRUBS the users row rather than deleting it, so no FK action fires
  there — two mechanisms, each covering what the other cannot.
- **There is no ``peer_connection_id`` column.** An earlier draft stored the
  connection that authorised a peer assignment, with a CHECK tying the two
  columns together. Measured 2026-09-09 on a real PostgreSQL server: deleting the peer's
  account fires TWO independent foreign-key actions on this row (assignee to
  NULL, connection to NULL) and the CHECK rejects whichever intermediate state
  comes first — and no cascade ORDER is guaranteed, so every cross-column CHECK
  here is violable. ``CHECK`` constraints cannot be ``DEFERRABLE`` in
  PostgreSQL, so the column had to go rather than the invariant. Nothing is
  lost: ``peer_connections`` holds ONE row per pair for life (re-requests are
  status transitions), so the pair ``(owner, assignee)`` IS the connection, and
  the service resolves it at every write anyway — D8's rule that a share is
  re-checked at execution time, never trusted from a stored row.
- **The event log carries no ``updated_at``.** A ledger row is never updated
  (the ``peer_access_log`` precedent).
- **A built-in lane is a mark on the ticket, with no constraint of its own**
  (2026-12-23). ``feedback_lane`` says « Idées » or « Bugs »; a ticket filed
  there has no category and is held by the administration
  (``assignee_kind = 'admin'``, a role: ``assignee_user_id`` stays NULL, so the
  NULL convention above is read AFTER the kind). Those three facts are tied by
  the service alone, for the reason the second shape gives: a foreign-key
  action touches two of the columns.

Status columns are ``String(20)`` + lowercase ``str``-Enum values (the
``open_loops`` / ``peers`` pattern), never ``Enum(native_enum=False)``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import OUT_OF_TURN_EXECUTION_MODE_DEFAULT
from src.domains.workboard.constants import (
    RUN_ID_MAX_CHARS,
    STATUS_ORDER,
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    RunOutcome,
    TicketEventKind,
    TicketPriority,
    TicketStatus,
)
from src.infrastructure.database.models import BaseModel, UUIDMixin
from src.infrastructure.database.session import Base

#: What the psql prompt tells a DBA the vocabulary columns hold.
#: DERIVED, because a comment is documentation the database itself carries and
#: a hand-written copy drifts in silence: it still listed ``cancelled`` — gone
#: at lot 8 — and had never learnt ``confirming``, added at lot 7. Deriving it
#: makes the next change a drift the migration check asks about.
_STATUS_VOCABULARY: str = " | ".join(STATUS_ORDER)
_OUTCOME_VOCABULARY: str = " | ".join(outcome.value for outcome in RunOutcome)
_EVENT_VOCABULARY: str = " | ".join(kind.value for kind in TicketEventKind)
_HOLDER_VOCABULARY: str = " | ".join(kind.value for kind in AssigneeKind)
_ACTOR_VOCABULARY: str = " | ".join(kind.value for kind in ActorKind)
_LANE_VOCABULARY: str = " | ".join(lane.value for lane in FeedbackLane)


class WorkboardTicket(BaseModel):
    """A unit of work with a lifecycle, an assignee and a result."""

    __tablename__ = "workboard_tickets"

    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="The board it was created on. Dies with the account.",
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="Parent ticket (ONE level — a child never has children).",
    )
    title: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="What the ticket is.",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="The brief LIA runs when assigned; the owner's words.",
    )
    done_when: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "When the ticket is done, one criterion per line — the owner's words; "
            "each run that ends is checked against it (lot 29b)."
        ),
    )
    close_when_met: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Whether a kept contract closes the ticket instead of asking for validation.",
    )
    contract_verdict: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
        comment=(
            "The last check of the contract: outcome, criteria, question, reason, "
            "passes, run_id. NULL until a run is checked, and once a person reopens it."
        ),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TicketStatus.TODO.value,
        comment=_STATUS_VOCABULARY,
    )
    priority: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=TicketPriority.MEDIUM.value,
        comment="low | medium | high | urgent",
    )
    start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC instant work may start.",
    )
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC instant it is due.",
    )
    assignee_kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=AssigneeKind.HUMAN.value,
        comment=f"{_HOLDER_VOCABULARY} — whose hands, whose assistant, or the administration.",
    )
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Account holding it; NULL means the owner does. SET NULL releases it.",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Order inside a column, on the OWNER's board.",
    )
    follow_owner: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Owner wants chat notifications about this ticket.",
    )
    follow_assignee: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Assignee wants chat notifications; reset on reassignment.",
    )
    created_by: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=ActorKind.USER.value,
        comment=f"{_ACTOR_VOCABULARY} — who created it.",
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        comment="When status last changed (closed-hide filter, waiting-too-long nudge).",
    )
    execution_mode: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=OUT_OF_TURN_EXECUTION_MODE_DEFAULT,
        server_default=OUT_OF_TURN_EXECUTION_MODE_DEFAULT,
        comment=(
            "pipeline | react — how LIA runs THIS ticket. The person may change "
            "it at any point of the ticket's life; the next run reads it."
        ),
    )
    run_not_before: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Quota back-off; set by the sweep only.",
    )
    run_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="A run holds this ticket since.",
    )
    run_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Attempts of the CURRENT run.",
    )
    run_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Runs in the ticket's life (bounds the hidden transcripts).",
    )
    last_run_id: Mapped[str | None] = mapped_column(
        String(RUN_ID_MAX_CHARS),
        nullable=True,
        comment="run_id of the last run (registers join key).",
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC instant the last run ended.",
    )
    last_run_outcome: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment=_OUTCOME_VOCABULARY,
    )
    last_run_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Typed code + bounded message; never a traceback.",
    )
    last_run_tokens_in: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Prompt tokens the last run spent.",
    )
    last_run_tokens_out: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Completion tokens the last run spent.",
    )
    last_run_tokens_cache: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Cached prompt tokens the last run read.",
    )
    last_run_google_requests: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Google API requests the last run made.",
    )
    last_run_cost_eur: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 6),
        nullable=True,
        comment="Cost of the last run, snapshotted from token_usage_logs.",
    )
    total_tokens_in: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Prompt tokens every run of this ticket has spent.",
    )
    total_tokens_out: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Completion tokens every run has produced.",
    )
    total_tokens_cache: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Cached prompt tokens every run has read.",
    )
    total_google_requests: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Google API requests every run has made.",
    )
    total_cost_eur: Mapped[Decimal] = mapped_column(
        Numeric(12, 6),
        nullable=False,
        default=Decimal("0"),
        server_default="0",
        comment="What this ticket has cost since it was created, run by run.",
    )
    last_nudged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Last heartbeat notification that surfaced this ticket (cooldown).",
    )
    nudge_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="How many notifications surfaced this ticket.",
    )
    pending_action: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "The draft the person must confirm on the ticket (lot 7): draft_id, "
            "draft_type, draft_content, tool_name, question, approved."
        ),
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workboard_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment=(
            "The OWNER's category — the board lane it is filed under. NULL means "
            "not filed; SET NULL when the category goes, never the ticket."
        ),
    )
    feedback_lane: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment=(
            f"{_LANE_VOCABULARY} — the built-in lane it is filed in, held by the "
            "administration; NULL for none."
        ),
    )
    created_run_id: Mapped[str | None] = mapped_column(
        String(RUN_ID_MAX_CHARS),
        nullable=True,
        comment=(
            "run_id of the chat turn that created it (registers join key); "
            "NULL when made on the board."
        ),
    )

    # NOTE: no ORM relationship to User — the two FKs + the purge handle
    # deletion, and an unused relationship creates mapper import-order
    # landmines (same decision as OpenLoop and UserMCPServer).

    __table_args__ = (
        Index("ix_workboard_tickets_owner_status", "owner_user_id", "status"),
        Index("ix_workboard_tickets_assignee_status", "assignee_user_id", "status"),
        # The sweep's eligibility scan (lot 2). Partial: the vast majority of a
        # board is not waiting for LIA, and the index should not carry it.
        Index(
            "ix_workboard_tickets_lia_todo",
            "start_at",
            postgresql_where=text(
                "assignee_kind = 'lia' AND status = 'todo' AND run_claimed_at IS NULL"
            ),
        ),
        # The administration's arm of the board's predicate names no account
        # (« held by the administration », for whoever administers): without an
        # index of its own it would make every board read a scan of the table.
        # Partial, like the sweep's: almost no ticket is a feedback ticket.
        Index(
            "ix_workboard_tickets_admin_held",
            "feedback_lane",
            "status",
            postgresql_where=text(f"assignee_kind = '{AssigneeKind.ADMIN.value}'"),
        ),
    )

    @property
    def effective_assignee_id(self) -> uuid.UUID:
        """The account that actually holds this ticket.

        ``assignee_user_id`` is NULL when the owner holds it — the shape that
        makes a departing peer release the ticket automatically. Every reader
        goes through this property rather than repeating the convention, so
        « who holds it » has one implementation.

        The administration is no account: for a ticket it holds
        (``assignee_kind = 'admin'``) this answers the owner too — the one
        account the row can name — and whoever needs « who holds it » reads the
        kind first.

        Returns:
            The assignee's id, or the owner's when no other account holds it.
        """
        return self.assignee_user_id or self.owner_user_id

    def __repr__(self) -> str:
        return (
            f"<WorkboardTicket(id={self.id}, status={self.status}, "
            f"assignee_kind={self.assignee_kind})>"
        )


class WorkboardCategory(BaseModel):
    """A name the owner of a board files tickets under — one lane per name.

    Two shapes are load-bearing:

    - **the category is the OWNER's.** A ticket carries ONE ``category_id`` and
      it names a category of the ticket's owner; a peer who holds the ticket
      reads the lane and cannot refile it (owner arbitration, 2026-11-11). The
      service holds that invariant — the database cannot tie a ticket's owner
      to its category's without a composite key nothing else here needs.
    - **uniqueness is held on the FOLDED name.** ``name_key`` is
      ``fold_name(name)``, computed in Python by the one folding authority
      (ADR-185) and stored, so the constraint and the service agree on what
      « the same name » means: re-expressing the fold in SQL would make the
      database a second authority on it.
    """

    __tablename__ = "workboard_categories"

    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="Whose category. Dies with the account.",
    )
    name: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="What the person called it, trimmed, single-spaced.",
    )
    name_key: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="fold_name(name): the identity uniqueness is held on.",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Order of the lane on the owner's board, dense from 0.",
    )

    __table_args__ = (
        # Leads with the owner, so it also serves every « my categories » read:
        # a separate index on the owner alone would be a second copy of it.
        UniqueConstraint("owner_user_id", "name_key", name="uq_workboard_categories_owner_name"),
    )

    def __repr__(self) -> str:
        return f"<WorkboardCategory(id={self.id}, position={self.position})>"


class WorkboardComment(BaseModel):
    """One comment on a ticket, by a person or by LIA (a run's answer)."""

    __tablename__ = "workboard_comments"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="The ticket this comment belongs to.",
    )
    author_kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment=_ACTOR_VOCABULARY,
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Who wrote it; NULL once that account is gone.",
    )
    body: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Plain text.",
    )
    run_id: Mapped[str | None] = mapped_column(
        String(RUN_ID_MAX_CHARS),
        nullable=True,
        comment="The run that wrote it, when LIA did.",
    )

    def __repr__(self) -> str:
        return f"<WorkboardComment(id={self.id}, author_kind={self.author_kind})>"


class WorkboardTicketEvent(Base, UUIDMixin):
    """Append-only history of a ticket: what people did, and when a run ran.

    Immutable (``created_at`` only, the ``peer_access_log`` pattern): rows are
    never updated, so ``TimestampMixin`` would carry a column that lies.
    """

    __tablename__ = "workboard_ticket_events"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="The ticket this event belongs to.",
    )
    actor_kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment=_ACTOR_VOCABULARY,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Who acted; NULL once that account is gone.",
    )
    kind: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment=_EVENT_VOCABULARY,
    )
    payload: Mapped[dict[str, object] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Bounded {from, to} facts; never free text.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        comment="When it happened (UTC).",
    )

    def __repr__(self) -> str:
        return f"<WorkboardTicketEvent(id={self.id}, kind={self.kind})>"


class WorkboardTicketLink(Base, UUIDMixin):
    """« This ticket comes after that one »: an order between two tickets (lot 29a).

    Distinct from ``parent_id``, which decomposes a task: a link ORDERS two tickets
    of one board, and the sweep takes a ticket only once every ticket it comes after
    is done. The service keeps both ends on the owner's board and the graph free of
    loops; the database keeps a ticket from coming after itself.

    Both foreign keys CASCADE: a deleted ticket takes its links with it, and the
    ticket that waited for it no longer does. The self-link check spans the two
    columns, which ``test_no_cross_column_check_can_survive_a_cascade`` forbids on
    the ticket table — a SET NULL there leaves an intermediate row the check
    rejects. A cascade DELETES this row instead, so the check never meets one;
    deleting a parent whose two linked sub-tickets go at once proves it on
    PostgreSQL.

    Immutable (``created_at`` only): a link is added or removed, never edited.
    """

    __tablename__ = "workboard_ticket_links"

    predecessor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="The ticket that must be done first.",
    )
    successor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="CASCADE"),
        nullable=False,
        comment="The ticket that waits for it.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        comment="When the order was set (UTC).",
    )

    __table_args__ = (
        # Leads with the follower: « what does this ticket wait for » is the sweep's
        # and the brief's question; the other end's own index serves « what waits
        # for it » and the cascade.
        UniqueConstraint("successor_id", "predecessor_id", name="uq_workboard_ticket_links_pair"),
        CheckConstraint(
            "successor_id <> predecessor_id", name="ck_workboard_ticket_links_not_self"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<WorkboardTicketLink(successor={self.successor_id}, "
            f"predecessor={self.predecessor_id})>"
        )
