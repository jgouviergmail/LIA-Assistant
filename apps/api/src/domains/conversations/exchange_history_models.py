"""What was said in a discussion, kept beyond it (ADR-416)."""

from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Final
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    CONVERSATION_RUN_ID_MAX_LENGTH,
    EXCHANGE_HISTORY_KIND_MAX_CHARS,
    EXCHANGE_HISTORY_VECTOR_DIMENSIONS,
)
from src.infrastructure.database.models import BaseModel


class ExchangeAuthor(StrEnum):
    """Who said it: the person, or LIA."""

    PERSON = "person"
    LIA = "lia"


#: The archive's role of a row → who said it. A role absent here wrote no exchange.
AUTHOR_BY_ROLE: Final[Mapping[str, ExchangeAuthor]] = MappingProxyType(
    {"user": ExchangeAuthor.PERSON, "assistant": ExchangeAuthor.LIA}
)


class ExchangeRecord(BaseModel):
    """One message of a discussion, as words, kept after its discussion is reset or deleted.

    The weak memory of the four (ADR-416): everything that was said, by the person and
    by LIA, dated, and nothing more reliable than that — either of them may have been
    wrong. A COPY, never a link: ``message_id`` and ``conversation_id`` name where it
    was said and carry no foreign key, so retiring a discussion never touches a row.
    Only its age removes one (the account's own count of days), or the person.

    The words are stored like an archived message and never appear in a log.
    """

    __tablename__ = "exchange_history"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[UUID] = mapped_column(
        nullable=False,
        comment="The archived message this row copies; no foreign key: it outlives it.",
    )
    conversation_id: Mapped[UUID] = mapped_column(
        nullable=False,
        comment="The discussion it was said in; no foreign key: it outlives it.",
    )
    run_id: Mapped[str | None] = mapped_column(
        String(CONVERSATION_RUN_ID_MAX_LENGTH),
        nullable=True,
        comment="The turn it belongs to: what joins an answer to the words that asked for it.",
    )
    author: Mapped[ExchangeAuthor] = mapped_column(
        SAEnum(
            ExchangeAuthor,
            name="exchange_history_author",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda authors: [author.value for author in authors],
            validate_strings=True,
        ),
        nullable=False,
        comment="Who said it: the person, or LIA.",
    )
    kind: Mapped[str | None] = mapped_column(
        String(EXCHANGE_HISTORY_KIND_MAX_CHARS),
        nullable=True,
        comment="What the archive named the row (a notification, a reminder); NULL: a turn.",
    )
    automated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="A routine's instruction replayed by the scheduler, not words typed then.",
    )
    words: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="What was said, as words: an HTML answer is kept as its text.",
    )
    written_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="When it was said; the instant its count of days starts from.",
    )
    # Never loaded with a row: a reader ranks by it in the database and reads words
    # (pgvector hands a vector to Python parsed float by float).
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EXCHANGE_HISTORY_VECTOR_DIMENSIONS),
        nullable=True,
        deferred=True,
        deferred_raiseload=True,
        comment="The vector its turn computed for the person's message; NULL: none was.",
    )

    __table_args__ = (
        Index("uq_exchange_history_message", "message_id", unique=True),
        Index("ix_exchange_history_owner_written", "user_id", "written_at", "id"),
        CheckConstraint("char_length(words) > 0", name="ck_exchange_history_words"),
    )
