"""Re-open, for free, the article bodies a feed's teaser stood for.

Until 2026-12-13 a feed's body made its article « full » and the publisher's page was never
read (ADR-402 amendment 2026-12-13): the body prepared when a person opened such an article
is the feed's teaser or a picture's caption, shown as the whole text. Its live preparation is
removed when it called no model, so the next opening reads the page; one a model was paid for
stays (preparing it again would bill again), as does every kept copy (the person's own record).

Revision ID: a3f6c1d9e274
Revises: 4d4dc839e9a2
Create Date: 2026-12-13 14:00:00.000000+00:00
"""

from collections.abc import Sequence
from typing import Final

from sqlalchemy import text

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3f6c1d9e274"
down_revision: str | None = "4d4dc839e9a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: A live body preparation (never a kept copy's) of a revision a feed declared whole, for which
#: no model call was ever reserved.
REOPEN_FREE_BODIES: Final = """
    DELETE FROM news_translations AS t
    USING news_article_revisions AS r
    WHERE t.revision_id = r.id
      AND t.saved_id IS NULL
      AND t.part = 'body'
      AND r.content_kind = 'full'
      AND NOT EXISTS (SELECT 1 FROM news_job_calls AS c WHERE c.job_id = t.job_id)
"""


def upgrade() -> None:
    """Remove the free body preparations built from a feed's declared « full » body."""
    op.get_bind().execute(text(REOPEN_FREE_BODIES))


def downgrade() -> None:
    """Nothing to restore: a removed preparation is rebuilt, for free, at its next opening."""
