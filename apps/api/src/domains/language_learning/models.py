"""The learning store: profiles, the notebook and its reviews, session summaries (ADR-396)."""

from datetime import datetime
from typing import get_args
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.core.i18n_types import Language
from src.core.language_learning import CEFR_LEVELS
from src.infrastructure.database.models import BaseModel


def _one_of(column: str, values: tuple[str, ...]) -> str:
    """A CHECK clause admitting exactly ``values``, in their declared order."""
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


_LANGUAGES: tuple[str, ...] = get_args(Language)


class LanguageLearner(BaseModel):
    """One profile per account and practised language; its goals are encrypted."""

    __tablename__ = "language_learners"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    level: Mapped[str] = mapped_column(String(2), nullable=False)
    explanation_language: Mapped[str] = mapped_column(String(8), nullable=False)
    variant: Mapped[str] = mapped_column(String(8), nullable=False)
    goals_encrypted: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    practised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("user_id", "language", name="uq_language_learner_language"),
        CheckConstraint(_one_of("language", _LANGUAGES), name="ck_language_learner_language"),
        CheckConstraint(
            _one_of("explanation_language", _LANGUAGES), name="ck_language_learner_explanation"
        ),
        CheckConstraint(_one_of("level", CEFR_LEVELS), name="ck_language_learner_level"),
        CheckConstraint("revision > 0", name="ck_language_learner_revision"),
    )


NOTEBOOK_KINDS: tuple[str, ...] = ("word", "expression", "grammar", "culture")
NOTEBOOK_ORIGINS: tuple[str, ...] = ("debrief", "card", "drill", "manual")
MEMORY_STATES: tuple[str, ...] = ("learning", "review", "relearning")
REVIEW_MODES: tuple[str, ...] = ("flashcard", "typing", "cloze", "choice", "context", "drill")
CHALLENGES: tuple[str, ...] = ("too_easy", "right", "too_hard")


class LanguageNotebookEntry(BaseModel):
    """One word, expression, grammar point or culture note, with its review schedule.

    The words are encrypted; what the schedule and the lists read (kind, state, due
    instant) is content-free. The entry outlives the session it came from.
    """

    __tablename__ = "language_notebook_entries"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    source_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("training_attempts.id", ondelete="SET NULL")
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    step: Mapped[int | None] = mapped_column(SmallInteger)
    stability: Mapped[float | None] = mapped_column(Float)
    difficulty: Mapped[float | None] = mapped_column(Float)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    known: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)

    __table_args__ = (
        UniqueConstraint("user_id", "language", "fingerprint", name="uq_language_notebook_term"),
        CheckConstraint(_one_of("language", _LANGUAGES), name="ck_language_notebook_language"),
        CheckConstraint(_one_of("kind", NOTEBOOK_KINDS), name="ck_language_notebook_kind"),
        CheckConstraint(_one_of("origin", NOTEBOOK_ORIGINS), name="ck_language_notebook_origin"),
        CheckConstraint(_one_of("state", MEMORY_STATES), name="ck_language_notebook_state"),
        CheckConstraint(
            "reps >= 0 AND lapses >= 0 AND revision > 0", name="ck_language_notebook_counts"
        ),
        Index("ix_language_notebook_due", "user_id", "language", "due_at"),
        Index("ix_language_notebook_listing", "user_id", "language", "created_at", "id"),
    )


class LanguageReviewLog(BaseModel):
    """One review or in-context reuse, without any words: what progress is measured from."""

    __tablename__ = "language_review_log"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("language_notebook_entries.id", ondelete="SET NULL"), index=True
    )
    command_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    first_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "command_id", name="uq_language_review_command"),
        CheckConstraint("rating BETWEEN 1 AND 4", name="ck_language_review_rating"),
        CheckConstraint(_one_of("mode", REVIEW_MODES), name="ck_language_review_mode"),
        CheckConstraint(_one_of("language", _LANGUAGES), name="ck_language_review_language"),
        Index("ix_language_review_history", "user_id", "language", "reviewed_at"),
    )


class LanguageSessionMetrics(BaseModel):
    """What a debriefed session taught, in counts and categories only (never words).

    It outlives its session, like a notebook entry: deleting or expiring the session
    detaches it, so progress keeps its history.
    """

    __tablename__ = "language_session_metrics"

    attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("training_attempts.id", ondelete="SET NULL")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    level: Mapped[str] = mapped_column(String(2), nullable=False)
    activity: Mapped[str] = mapped_column(String(16), nullable=False)
    situation: Mapped[str | None] = mapped_column(String(48))
    modality: Mapped[str] = mapped_column(String(16), nullable=False)
    objectives_met: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    objectives_total: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    corrections: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    entries_added: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    challenge: Mapped[str | None] = mapped_column(String(16))

    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_language_metrics_attempt"),
        CheckConstraint(_one_of("language", _LANGUAGES), name="ck_language_metrics_language"),
        CheckConstraint(_one_of("level", CEFR_LEVELS), name="ck_language_metrics_level"),
        CheckConstraint(
            "challenge IS NULL OR " + _one_of("challenge", CHALLENGES),
            name="ck_language_metrics_challenge",
        ),
        CheckConstraint(
            "objectives_met >= 0 AND objectives_met <= objectives_total AND entries_added >= 0",
            name="ck_language_metrics_counts",
        ),
        Index("ix_language_metrics_history", "user_id", "language", "created_at"),
    )
