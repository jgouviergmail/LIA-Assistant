"""A refused News translation records when it is offered again, instead of retiring its article.

Until 2026-12-13 a refused projection was final for the automatic pass: production counted
103 titles « awaiting translation » that nothing would ever prepare, 93 of them refused by a
figure rule corrected on 2026-12-05 (ADR-402 amendment 2026-12-13). A projection now records
its paid attempts, the rules version they were judged under and when it is offered again
(`translation/retry_policy.py`). Every existing refusal whose outcome is known is offered again
once, at the next pass; an unknown outcome stays for the person alone (ADR-221).

Revision ID: b81e4c7d2f95
Revises: a3f6c1d9e274
Create Date: 2026-12-13 14:10:00.000000+00:00
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from sqlalchemy import text

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b81e4c7d2f95"
down_revision: str | None = "a3f6c1d9e274"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: A live refusal whose outcome is known: offered to the automatic pass again, once, now.
OFFER_KNOWN_REFUSALS_AGAIN: Final = """
    UPDATE news_translations AS t
    SET retry_at = now()
    WHERE t.saved_id IS NULL
      AND t.state IN ('refused', 'stale')
      AND NOT EXISTS (
          SELECT 1 FROM news_jobs AS j WHERE j.id = t.job_id AND j.state = 'uncertain'
      )
"""


def upgrade() -> None:
    """Record each refusal's verdict, and offer the known ones again."""
    op.add_column(
        "news_translations",
        sa.Column("attempts", sa.SmallInteger(), server_default="0", nullable=False),
    )
    op.add_column(
        "news_translations", sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("news_translations", sa.Column("rules_version", sa.SmallInteger(), nullable=True))
    op.create_check_constraint("ck_news_translation_attempts", "news_translations", "attempts >= 0")
    op.get_bind().execute(text(OFFER_KNOWN_REFUSALS_AGAIN))


def downgrade() -> None:
    """Drop the verdicts: every refusal is final again for the automatic pass."""
    op.drop_constraint("ck_news_translation_attempts", "news_translations", type_="check")
    op.drop_column("news_translations", "rules_version")
    op.drop_column("news_translations", "retry_at")
    op.drop_column("news_translations", "attempts")
