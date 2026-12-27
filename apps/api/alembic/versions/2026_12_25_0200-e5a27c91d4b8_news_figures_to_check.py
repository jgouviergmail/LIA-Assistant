"""A prepared News title says when a figure of it is to be checked, instead of being refused.

Until 2026-12-25 a title or a lead holding a figure its check could not vouch for was refused,
paid for up to three times, then left unavailable (ADR-402 amendment (t)): nothing could be said
beside a title in a list. The projection now names which of the two holds such a figure
(`figures_to_check`), and every list that shows it says so beside it.

An existing title passed the stricter rule that refused any doubt: it has nothing to check, which
is what the default says. The titles refused before are offered again by the rules version
(`NEWS_TRANSLATION_RULES_VERSION`), not by this revision.

Revision ID: e5a27c91d4b8
Revises: 7750f6c3a86d
Create Date: 2026-12-25 02:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a27c91d4b8"
down_revision: str | None = "7750f6c3a86d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the parts of a title whose figure is to be checked, none by default."""
    op.add_column(
        "news_translations",
        sa.Column(
            "figures_to_check",
            postgresql.ARRAY(sa.String(7)),
            server_default="{}",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_news_translation_figures_to_check",
        "news_translations",
        "figures_to_check <@ ARRAY['title', 'preview']::varchar[]",
    )


def downgrade() -> None:
    """Drop the parts: a title published with a doubt stays shown, without its mention."""
    op.drop_constraint("ck_news_translation_figures_to_check", "news_translations", type_="check")
    op.drop_column("news_translations", "figures_to_check")
