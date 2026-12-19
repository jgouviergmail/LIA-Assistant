"""The feed's one table: when each card was added, and whether the person removed it.

``feed_entries`` holds no content at all — a card is drawn from its source at every display —
only the KEY of an occurrence (the news a card tells, never the object: a ticket updated twice
is two keys), the instant an update first met it, and the instant the person removed it. A row
outlives the deepest history a person may choose (``feed_entries_retention_days``) and is purged
by the updates themselves: no scheduler.

``kind`` is a plain string carrying a ``FeedKind`` value (the ``open_loops`` / ``workboard``
pattern): a kind added later needs no migration.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.domains.feed.constants import FEED_ITEM_KEY_MAX_LENGTH, FEED_KIND_MAX_LENGTH
from src.infrastructure.database.models import UUIDMixin
from src.infrastructure.database.session import Base


class FeedEntry(Base, UUIDMixin):
    """One card the feed met: its occurrence key, when it was added, whether it was removed."""

    __tablename__ = "feed_entries"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "item_key", name="uq_feed_entries_item"),
        # The display reads an account's keys, the purge its oldest: both by owner and date.
        Index("ix_feed_entries_owner_added", "user_id", "added_at", "id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account whose feed met this card.",
    )
    kind: Mapped[str] = mapped_column(
        String(FEED_KIND_MAX_LENGTH),
        nullable=False,
        comment="The card's FeedKind value.",
    )
    item_key: Mapped[str] = mapped_column(
        String(FEED_ITEM_KEY_MAX_LENGTH),
        nullable=False,
        comment="The occurrence the card tells (identifiers only, never content).",
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="When an update first met the card (UTC): the instant the card shows.",
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the person removed the card from the feed (UTC); NULL while shown.",
    )

    def __repr__(self) -> str:
        return f"<FeedEntry(id={self.id}, kind={self.kind})>"
