"""How the person wants their feed — the column of ``users`` it lives in (ADR-422).

A declarative mixin like ``TurnPreferencesColumns``: one nullable JSONB column per feature
(the ``briefing_preferences`` arbitration), written as a NEW dict every time (the JSONB
new-dict rule) and read through ``domains/feed/preferences.read_feed_preferences``, which
tolerates a value written by an older release. NULL means never chosen: the owner's defaults.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column


class FeedPreferencesColumns:
    """Mapped column of the feed preferences (a declarative mixin)."""

    feed_preferences: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Feed preferences (ADR-422): refresh interval, history depth, hidden kinds, the "
            "last card seen; NULL = defaults."
        ),
    )
