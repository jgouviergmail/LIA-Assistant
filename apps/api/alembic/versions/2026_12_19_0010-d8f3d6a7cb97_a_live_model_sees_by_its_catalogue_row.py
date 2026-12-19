"""A live model sees by its catalogue row: six rows that take images say so.

Revision ID: d8f3d6a7cb97
Revises: 1f6c3e8a9b27
Create Date: 2026-12-19 00:10:00.000000

Owner request, 2026-12-18: the camera « doit devenir une vérification obligatoire quand je
te demande d'ajouter un nouveau modèle et que cela soit bien porté et géré par l'export et
l'import de modèle et également dans les caractéristiques techniques des modèles ». Until
this revision each live provider listed in code the models that take the camera, while
``llm_models.supports_vision`` -- the capability the administrator sees, edits, exports and
imports with the workbook -- said « no » for six models that take images. The live camera
now reads that column (ADR-299 amendment 2026-12-18, ``domains/live/model_vision.py``), so
the six rows say what their vendors publish:

* ``gemini-3.8-live``, ``gemini-3.8-live-extended-thinking`` and the three
  ``gemini-2.5-flash-native-audio`` rows read the images sent as ``realtimeInput.video``
  (ai.google.dev live guide « Sending video », read 2026-12-04), and their tariffs price
  them (« audio / video », the pricing page read the same day);
* ``gpt-realtime-1.5`` takes images: the OpenAI Realtime API's « Image » row, $5.00 per 1M
  input tokens (developers.openai.com/api/docs/pricing, read 2026-12-18). No live wire of
  LIA opens it: the row is corrected for the catalogue's truth alone.

The correction is written whatever the row's provenance. An instance may hold these rows
``verified`` with « no »: an administrator saved the row as the form showed it, while the
column decided nothing about the camera, which the code listed. No one could say « no
camera » through it, so the revision carries every live model's CURRENT camera onto the
column that now decides it: nothing a person sees changes. The vendored registries hold no
vision fact for any of the six, so the catalogue sync proposes nothing back. The reference
seed carries the same values; a guard test holds the two equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d8f3d6a7cb97"
down_revision: str | None = "1f6c3e8a9b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The models that take images while their catalogue row said not, by name -> provider.
SEEING_MODELS: dict[str, str] = {
    "gemini-2.5-flash-native-audio-latest": "gemini",
    "gemini-2.5-flash-native-audio-preview-09-2025": "gemini",
    "gemini-2.5-flash-native-audio-preview-12-2025": "gemini",
    "gemini-3.8-live": "gemini",
    "gemini-3.8-live-extended-thinking": "gemini",
    "gpt-realtime-1.5": "openai",
}

SET_SEES = sa.text("""
    UPDATE llm_models
       SET supports_vision = true, updated_at = NOW()
     WHERE provider = CAST(:provider AS llm_provider_enum)
       AND model_name = :model_name
       AND NOT supports_vision
    """)

#: Downgrade: the six rows said « no » before this revision, in every instance it reaches.
SET_BLIND = sa.text("""
    UPDATE llm_models
       SET supports_vision = false, updated_at = NOW()
     WHERE provider = CAST(:provider AS llm_provider_enum)
       AND model_name = :model_name
       AND supports_vision
    """)


def model_params(model_name: str) -> dict[str, str]:
    """The bind parameters of one row.

    Args:
        model_name: A key of :data:`SEEING_MODELS`.

    Returns:
        The parameters both statements take.
    """
    return {"model_name": model_name, "provider": SEEING_MODELS[model_name]}


def upgrade() -> None:
    """Say on each row that the model takes images."""
    bind = op.get_bind()
    for name in SEEING_MODELS:
        written = bind.execute(SET_SEES, model_params(name)).rowcount
        logger.info("live model vision: %s rows written=%d", name, written)


def downgrade() -> None:
    """Give the six rows back the « no » they held."""
    bind = op.get_bind()
    for name in SEEING_MODELS:
        bind.execute(SET_BLIND, model_params(name))
