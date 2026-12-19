"""A routine names the discussion it runs in.

Revision ID: 1f6c3e8a9b27
Revises: d2e10cbe3dd4
Create Date: 2026-12-18 23:30:00.000000

Owner request, 2026-12-18: « pouvoir définir une discussion cible dans laquelle s'exécutera
l'action planifiée … Si la discussion sélectionnée ou définie a été supprimée elle sera
automatiquement recréée. Si [elle] a été renommée entre temps => aucun impact ». Every
scheduled tick ran in Main until this revision (ADR-378 amendment 2026-11-14); a routine now
holds its discussion by IDENTITY, which a rename or a reset keeps, and the NAME it is created
under at its first run, or recreated under once the discussion was deleted (a deletion erases
the discussion's own title, so the routine keeps its copy — ADR-378 amendment 2026-12-18).

Two nullable columns, no backfill: an existing routine reads as running in Main, as it did.
The identity is ``SET NULL`` when its discussion row is purged (the account erasure deletes
conversations before routines) and indexed, since that action and the deletion that records
the last name both read it. The CHECK spans the identity and its name, of which the foreign
key nulls only the identity: every state it leaves is accepted (ADR-276).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1f6c3e8a9b27"
down_revision: str | Sequence[str] | None = "d2e10cbe3dd4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "scheduled_actions"
_ID = "target_conversation_id"
_TITLE = "target_conversation_title"
_CHECK = "ck_scheduled_actions_discussion_named"
#: Word for word the model's comments (``scheduled_actions/models.py``): the replay compares them.
_ID_COMMENT = (
    "The discussion the routine runs in, by identity (a rename or a reset keeps it). "
    "NULL with a name: to create at the next run; NULL with none: Main (ADR-378)."
)
_TITLE_COMMENT = "The name the routine's discussion is created, or recreated once deleted, under."
#: ``CONVERSATION_TITLE_MAX_LENGTH`` when this revision was written; a migration never reads
#: a constant that may change after it.
_TITLE_MAX_LENGTH = 500


def upgrade() -> None:
    """Let a routine name its discussion, and keep the name it is recreated under."""
    op.add_column(
        _TABLE,
        sa.Column(
            _ID,
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
            comment=_ID_COMMENT,
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(_TITLE, sa.String(_TITLE_MAX_LENGTH), nullable=True, comment=_TITLE_COMMENT),
    )
    op.create_index(op.f(f"ix_{_TABLE}_{_ID}"), _TABLE, [_ID])
    op.create_check_constraint(_CHECK, _TABLE, f"{_ID} IS NULL OR {_TITLE} IS NOT NULL")


def downgrade() -> None:
    """Every routine runs in Main again; the names they kept are dropped."""
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.drop_index(op.f(f"ix_{_TABLE}_{_ID}"), table_name=_TABLE)
    op.drop_column(_TABLE, _TITLE)
    op.drop_column(_TABLE, _ID)
