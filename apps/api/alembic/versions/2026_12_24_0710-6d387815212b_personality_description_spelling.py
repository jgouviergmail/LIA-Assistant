"""Spell the stock personalities' descriptions as their language spells them.

Six French descriptions were shipped without their accents on 2025-12-03 (« Pedagogue et
bienveillant, explications claires et structurees. »), and one Italian description with a
stray schwa. The settings show them under each personality, and since ADR-429 the guided
tour of a new account shows them too: the first words a French newcomer read about a tone
were misspelled.

Only a value LIA shipped is replaced: a row is corrected where it still holds the shipped
words, for the personality of that code and in that language. A description an
administrator rewrote is theirs and stays, as does a personality they retired. The
reference seed (``infrastructure/database/seeds/personalities_seed.sql``) carries the
corrected words for a fresh install; ``tests/unit/test_personality_description_spelling.py``
holds the two equal, and holds the shipped words to what the first migration wrote.

The instructions a model reads (``personalities.prompt_instruction``) are not touched:
their wording is a behaviour, changed only after a measurement.

Revision ID: 6d387815212b
Revises: af3477b1ab03
Create Date: 2026-12-24 07:10:00.000000+00:00
"""

from collections.abc import Sequence
from typing import Final

from sqlalchemy import text

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6d387815212b"
down_revision: str | None = "af3477b1ab03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (personality code, language, the words shipped, the words corrected)
CORRECTIONS: Final[tuple[tuple[str, str, str, str], ...]] = (
    (
        "cynic",
        "fr",
        "Rebelle caustique, humour noir et verites percutantes.",
        "Rebelle caustique, humour noir et vérités percutantes.",
    ),
    (
        "normal",
        "fr",
        "Neutre et factuel, adapte a toutes les situations.",
        "Neutre et factuel, adapté à toutes les situations.",
    ),
    (
        "enthusiastic",
        "fr",
        "Dynamique et motive, debordant d'energie positive !",
        "Dynamique et motivé, débordant d'énergie positive !",
    ),
    (
        "philosopher",
        "fr",
        "Reflexion approfondie, perspectives nuancees et sagesse.",
        "Réflexion approfondie, perspectives nuancées et sagesse.",
    ),
    (
        "influencer",
        "fr",
        "Ego surdimensionne, style tendance et branche.",
        "Ego surdimensionné, style tendance et branché.",
    ),
    (
        "professor",
        "fr",
        "Pedagogue et bienveillant, explications claires et structurees.",
        "Pédagogue et bienveillant, explications claires et structurées.",
    ),
    (
        "enthusiastic",
        "it",
        "Dinamic\u0259 e motivato, pieno di energia positiva!",
        "Dinamico e motivato, pieno di energia positiva!",
    ),
)

# One row at most per correction (a personality says one thing per language), and none where
# the words are no longer the ones given: each parameter is bound once.
_REPLACE: Final = text("""
    UPDATE personality_translations
    SET description = :wanted, updated_at = CURRENT_TIMESTAMP
    WHERE language_code = :language
      AND description = :held
      AND personality_id IN (SELECT id FROM personalities WHERE code = :code)
    """)


def upgrade() -> None:
    """Replace each shipped description still in place by its corrected words."""
    bind = op.get_bind()
    for code, language, shipped, corrected in CORRECTIONS:
        bind.execute(
            _REPLACE,
            {"code": code, "language": language, "held": shipped, "wanted": corrected},
        )


def downgrade() -> None:
    """Put the shipped words back where the corrected ones still stand."""
    bind = op.get_bind()
    for code, language, shipped, corrected in reversed(CORRECTIONS):
        bind.execute(
            _REPLACE,
            {"code": code, "language": language, "held": corrected, "wanted": shipped},
        )
