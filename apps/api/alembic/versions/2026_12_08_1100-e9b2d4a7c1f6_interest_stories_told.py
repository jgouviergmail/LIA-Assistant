"""What LIA told about an interest is remembered by its stories (ADR-407).

Revision ID: e9b2d4a7c1f6
Revises: 5e1c8a3f9b74
Create Date: 2026-12-08 11:00:00.000000

A notification about an interest used to be kept from repeating itself by an
embedding of its text, compared with those of the last ones. Measured in production
on 2026-12-07: 27 comparisons sat between 0.79 and 0.91 for a threshold of 0.90, two
were refused, and 47 % of the notifications linked an address already given for the
same interest within seven days. Two texts about the same article are not close
enough for a vector to say so; the article's own identity says it exactly.

- ``interest_notifications.story_keys`` — the stories a notification told: for each,
  a digest of its address and a digest of its headline's fingerprint (the same story
  under another outlet). A search leaves out what these keys hold. A row written
  before this revision gets the addresses its message linked (the sources block it
  was sent with; its headlines were never stored), under the key a search computes
  today — the memory does not start empty, so the first week after deployment does
  not tell again what the last one told. The address and block readers are the
  application's own, imported inside ``upgrade`` (never at module level: Alembic loads
  every revision to build its graph).
- ``user_interests.last_searched_at`` — when an interest was last searched and found
  to hold nothing to tell: it then rests like one that was told, instead of being
  searched again at the next pass.
- ``interest_notifications.content_embedding`` is dropped: nothing reads it any more.

The downgrade brings the embedding column back EMPTY (a vector cannot be recomputed
from here) and drops the two new columns.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e9b2d4a7c1f6"
down_revision: str | None = "5e1c8a3f9b74"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM columns carry the same comments.
_STORY_KEYS_COMMENT = (
    "Digests of the stories this notification told (address, headline fingerprint)."
)
_SEARCHED_COMMENT = "Last search that found nothing to tell; NULL when never."
#: The length of a story key at this revision (a truncated SHA-256), frozen.
_STORY_KEY_CHARS = 40


def upgrade() -> None:
    """Add the told stories and the dry-search stamp; drop the unread embedding."""
    op.add_column(
        "interest_notifications",
        sa.Column(
            "story_keys",
            postgresql.ARRAY(sa.String(_STORY_KEY_CHARS)),
            nullable=False,
            server_default=sa.text("'{}'"),
            comment=_STORY_KEYS_COMMENT,
        ),
    )
    op.add_column(
        "user_interests",
        sa.Column(
            "last_searched_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_SEARCHED_COMMENT,
        ),
    )
    op.drop_column("interest_notifications", "content_embedding")
    _remember_what_was_linked()


def _remember_what_was_linked() -> None:
    """Keep the addresses older messages linked as stories told, under today's keys."""
    from src.domains.interests.sources import sources_block_urls
    from src.domains.interests.stories import story_item_key
    from src.domains.shared.web_articles import canonical_url

    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, content FROM interest_notifications WHERE content IS NOT NULL")
    ).all()
    told = []
    for row_id, content in rows:
        canonical = (canonical_url(url, url) for url in sources_block_urls(content))
        keys = list(dict.fromkeys(story_item_key(url) for url in canonical if url))
        if keys:
            told.append({"row_id": row_id, "keys": keys})
    if told:
        bind.execute(
            sa.text(
                "UPDATE interest_notifications SET story_keys = :keys WHERE id = :row_id"
            ).bindparams(sa.bindparam("keys", type_=postgresql.ARRAY(sa.String(_STORY_KEY_CHARS)))),
            told,
        )


def downgrade() -> None:
    """Bring the embedding column back empty; drop the two columns of this revision."""
    op.add_column(
        "interest_notifications",
        sa.Column("content_embedding", postgresql.ARRAY(sa.Float()), nullable=True),
    )
    op.drop_column("user_interests", "last_searched_at")
    op.drop_column("interest_notifications", "story_keys")
