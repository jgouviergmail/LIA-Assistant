"""The tables of an account lived in by a model (spec 2026-12-22).

Three tables, all leaving with the account:

- ``residents``: one row per account an administrator declared lived in — the switch and
  its pause, the rhythm (the next wake and why, how the last session ended, the rest it
  asked for and its line), how far it has read, and the claim of the ONE session that may
  run: an owner token, the worker's boot and the server's word on that boot (ADR-378).
- ``resident_sessions``: one row per wake, facts only — what woke it, when, how it ended,
  what it did, and the run its own model calls are billed under, so that its cost is read
  from the ledger and never copied.
- ``resident_notes``: the notebook, one encrypted row per note, in the order it is read.

Vocabularies are stored by VALUE (``vocabulary.py``). The only foreign key of each table
is its account, so no constraint spans a column a foreign-key action touches (ADR-276).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.infrastructure.database.models import BaseModel, liveness_attested_column

#: A run's identifier, as wide as the usage ledger stores one (``token_usage_logs.run_id``).
RUN_ID_MAX_CHARS = 255
#: The stored width of a vocabulary word.
_WORD_MAX_CHARS = 16


def _by_value(enum: type[StrEnum], name: str) -> SAEnum:
    """A vocabulary stored by its VALUE, the word the code speaks, checked by the server."""
    return SAEnum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=_WORD_MAX_CHARS,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class Resident(BaseModel):
    """One account an administrator declared lived in by a model."""

    __tablename__ = "residents"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_residents_user"),
        # A claim is whole or absent, and nothing is attested without one.
        CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)"
            " AND (claim_token IS NULL) = (worker_boot_id IS NULL)"
            " AND (claim_token IS NOT NULL OR NOT liveness_attested)",
            name="ck_residents_claim",
        ),
        CheckConstraint(
            "(last_ending IS NULL) = (last_ended_at IS NULL)", name="ck_residents_last_session"
        ),
        CheckConstraint(
            "pause_note_encrypted IS NULL OR paused_at IS NOT NULL",
            name="ck_residents_pause_note",
        ),
        CheckConstraint("failures_in_a_row >= 0", name="ck_residents_failures"),
        CheckConstraint(
            "rest_asked_seconds IS NULL OR rest_asked_seconds >= 0",
            name="ck_residents_rest_asked",
        ),
        # The sweep's read: the accounts that may wake, by the instant they do.
        Index(
            "ix_residents_due",
            "next_wake_at",
            postgresql_where=text("enabled AND paused_at IS NULL AND claim_token IS NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account lived in; the row leaves with it.",
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
        comment="The administrator's switch: off, no session starts and every record stays.",
    )
    paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="When an administrator paused it; NULL while it runs."
    )
    pause_note_encrypted: Mapped[str | None] = mapped_column(
        Text, comment="The administrator's own words for the pause, encrypted."
    )
    born_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="When it was first declared lived in."
    )
    next_wake_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="When its next session is due: the instant it asked for, or an earlier one.",
    )
    wake_trigger: Mapped[WakeTrigger | None] = mapped_column(
        _by_value(WakeTrigger, "resident_wake_trigger"),
        comment=(
            "Why the next wake is due, when something other than its own rest set it; "
            "NULL for the instant it asked for."
        ),
    )
    last_read_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="How far it has read what arrived for it; advanced by a read alone.",
    )
    rest_asked_seconds: Mapped[int | None] = mapped_column(
        Integer, comment="The rest it asked for when it last rested, before a bound held it."
    )
    rest_line_encrypted: Mapped[str | None] = mapped_column(
        Text, comment="Its own line for its next wake, encrypted."
    )
    last_ending: Mapped[SessionEnd | None] = mapped_column(
        _by_value(SessionEnd, "resident_last_ending"), comment="How its last session ended."
    )
    last_ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="When its last session ended: the minimal rest is counted from it.",
    )
    failures_in_a_row: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="Sessions that failed in a row; each lengthens the next rest.",
    )
    claim_token: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        comment="Owner token of the session running now; NULL while it sleeps.",
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="When that session claimed the account."
    )
    worker_boot_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), comment="The worker boot running that session."
    )
    liveness_attested: Mapped[bool] = liveness_attested_column()


class ResidentSession(BaseModel):
    """One wake of a lived-in account: facts only, the administration's journal."""

    __tablename__ = "resident_sessions"
    __table_args__ = (
        CheckConstraint("(ending IS NULL) = (ended_at IS NULL)", name="ck_resident_sessions_ended"),
        CheckConstraint(
            "steps >= 0 AND turns >= 0 AND cards >= 0", name="ck_resident_sessions_counts"
        ),
        # The journal's page and the day's count: one account, by instant.
        Index("ix_resident_sessions_account", "user_id", "started_at"),
        # One account never runs two sessions: the claim says so, and so does the journal.
        Index(
            "uq_resident_sessions_open",
            "user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account that woke; the row leaves with it.",
    )
    trigger: Mapped[WakeTrigger] = mapped_column(
        _by_value(WakeTrigger, "resident_session_trigger"),
        nullable=False,
        comment="Why it started.",
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="NULL while the session runs."
    )
    ending: Mapped[SessionEnd | None] = mapped_column(
        _by_value(SessionEnd, "resident_session_ending"), comment="How it ended."
    )
    steps: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="Replies its model was asked for: the unit of the session's bound.",
    )
    turns: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="Turns it started with LIA.",
    )
    cards: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), comment="Cards it answered."
    )
    run_id: Mapped[str] = mapped_column(
        String(RUN_ID_MAX_CHARS),
        nullable=False,
        comment="The run its own model calls are billed under: its cost is read by it.",
    )


class ResidentNote(BaseModel):
    """One note of the notebook the resident keeps for itself, encrypted."""

    __tablename__ = "resident_notes"
    __table_args__ = (
        UniqueConstraint("user_id", "position", name="uq_resident_notes_position"),
        CheckConstraint("position >= 0", name="ck_resident_notes_position"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account whose notebook it is; the note leaves with it.",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Its place in the notebook: notes are read in this order.",
    )
    text_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, comment="The note's words, encrypted."
    )
