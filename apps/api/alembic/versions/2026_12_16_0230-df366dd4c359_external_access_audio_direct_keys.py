"""External access gains Audio Direct keys: a key that opens a Live session (spec 2026-12-15).

An Audio Direct key is a grant of its own kind (``audio_direct_key``), stored and hashed as an
API key is, with the same secret format. It opens the device's Live door and nothing else, and
it carries no level and no answer option: ``access_level`` becomes nullable, and the level check
becomes « an API key with its level, or an Audio Direct key with neither level nor option ».
The column comments follow the model's.

The downgrade DELETES the Audio Direct keys and their secrets — the former code cannot read a
key without a level — then restores the former checks and ``access_level NOT NULL``. The API
keys stay as they are.

Revision ID: df366dd4c359
Revises: 16a8d8aae1a9
Create Date: 2026-12-16 02:30:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "df366dd4c359"
down_revision: str | None = "16a8d8aae1a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "external_access_grants"

#: Mirrored EXACTLY by the model (``alembic check`` compares the comments).
_KIND_COMMENT = "personal_key | audio_direct_key."
_LEVEL_COMMENT = "read | standard | full for an API key; none for an Audio Direct key."
_KIND_CHECK = "kind IN ('personal_key','audio_direct_key')"
#: ``IS NOT NULL`` spelled out: a check fails only on FALSE, and ``NULL IN (…)`` is NULL.
_LEVEL_CHECK = (
    "(kind = 'personal_key' AND access_level IS NOT NULL "
    "AND access_level IN ('read','standard','full')) OR "
    "(kind = 'audio_direct_key' AND access_level IS NULL AND NOT concise_answers)"
)

#: What the downgrade restores (revision e1a7c3f9b2d4).
_FORMER_KIND_COMMENT = "personal_key."
_FORMER_LEVEL_COMMENT = "read | standard | full."
_FORMER_KIND_CHECK = "kind IN ('personal_key')"
_FORMER_LEVEL_CHECK = "access_level IN ('read','standard','full')"


def upgrade() -> None:
    """Admit the Audio Direct kind: a key without a level."""
    op.drop_constraint("ck_external_access_grants_level", _TABLE, type_="check")
    op.drop_constraint("ck_external_access_grants_kind", _TABLE, type_="check")
    op.alter_column(
        _TABLE,
        "kind",
        existing_type=sa.String(16),
        existing_nullable=False,
        comment=_KIND_COMMENT,
        existing_comment=_FORMER_KIND_COMMENT,
    )
    op.alter_column(
        _TABLE,
        "access_level",
        existing_type=sa.String(16),
        nullable=True,
        comment=_LEVEL_COMMENT,
        existing_comment=_FORMER_LEVEL_COMMENT,
    )
    op.create_check_constraint("ck_external_access_grants_kind", _TABLE, _KIND_CHECK)
    op.create_check_constraint("ck_external_access_grants_level", _TABLE, _LEVEL_CHECK)


def downgrade() -> None:
    """Delete the Audio Direct keys and their secrets, then restore the former checks."""
    op.execute(
        "DELETE FROM external_access_tokens WHERE grant_id IN "
        "(SELECT id FROM external_access_grants WHERE kind = 'audio_direct_key')"
    )
    op.execute("DELETE FROM external_access_grants WHERE kind = 'audio_direct_key'")
    op.drop_constraint("ck_external_access_grants_level", _TABLE, type_="check")
    op.drop_constraint("ck_external_access_grants_kind", _TABLE, type_="check")
    op.alter_column(
        _TABLE,
        "access_level",
        existing_type=sa.String(16),
        nullable=False,
        comment=_FORMER_LEVEL_COMMENT,
        existing_comment=_LEVEL_COMMENT,
    )
    op.alter_column(
        _TABLE,
        "kind",
        existing_type=sa.String(16),
        existing_nullable=False,
        comment=_FORMER_KIND_COMMENT,
        existing_comment=_KIND_COMMENT,
    )
    op.create_check_constraint("ck_external_access_grants_kind", _TABLE, _FORMER_KIND_CHECK)
    op.create_check_constraint("ck_external_access_grants_level", _TABLE, _FORMER_LEVEL_CHECK)
