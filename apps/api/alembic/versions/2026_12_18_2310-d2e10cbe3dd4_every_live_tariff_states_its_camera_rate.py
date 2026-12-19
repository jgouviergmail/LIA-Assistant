"""Every live tariff states its camera rate, 0 where the model takes no camera.

Revision ID: d2e10cbe3dd4
Revises: def90e92e5b5
Create Date: 2026-12-18 23:10:00.000000

Owner request, 2026-12-18: « pour les live, il faut généraliser ce coût vidéo/image car
cela va se généraliser, quitte à mettre 0 pour les modèles qui ne le proposent pas ». The
camera's rate is in its tariff's unit since the previous revision (ADR-299 amendment
2026-12-18): per 1M image tokens, or per minute (hour) of shared video. Every model of
kind ``realtime`` the reference bundle prices with an active tariff now states it; until
this revision five of them stated none:

* ``gpt-live-1``, ``gpt-live-1.1`` -- audio and text alone (their model pages): 0;
* ``realtime-1-mini`` -- Fish Audio's Realtime API takes audio alone: 0;
* ``gemini-live-duplex-1`` -- « $0.105 per minute, billed per second ($0.09 audio + $0.015
  video) » (aistudio.google.com/docs/pricing, read 2026-12-18): 0.015 per minute;
* ``gpt-realtime-1.5`` -- the OpenAI Realtime API's « Image » row, $5.00 per 1M input tokens
  (developers.openai.com/api/docs/pricing, read 2026-12-18): 5.

A rate is written only on the ACTIVE tariff, only where it states none, and only while the
tariff still bills in the unit the rate was read in: a price an administrator typed, or a
tariff moved to another unit, is never overwritten. The reference seed carries the same
values; a guard test holds the two equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d2e10cbe3dd4"
down_revision: str | None = "def90e92e5b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")


class CameraRate(NamedTuple):
    """A camera rate, USD per ``unit`` (the tariff's own)."""

    rate: str
    unit: str


#: The camera rate of every live model whose active tariff stated none, by model name.
CAMERA_RATES: dict[str, CameraRate] = {
    "gpt-live-1": CameraRate("0", "per_audio_minute"),
    "gpt-live-1.1": CameraRate("0", "per_audio_minute"),
    "realtime-1-mini": CameraRate("0", "per_audio_hour"),
    "gemini-live-duplex-1": CameraRate("0.015", "per_audio_minute"),
    "gpt-realtime-1.5": CameraRate("5", "per_1m_tokens"),
}

SET_CAMERA_RATE = sa.text("""
    UPDATE llm_model_pricing p
       SET video_input_unit_price = CAST(:rate AS numeric), updated_at = NOW()
      FROM llm_models m
     WHERE m.id = p.model_id
       AND m.model_name = :model_name
       AND p.is_active
       AND p.pricing_unit = CAST(:unit AS pricing_unit_enum)
       AND p.video_input_unit_price IS NULL
    """)

#: Downgrade: take back exactly the rate this revision wrote, never a different one.
CLEAR_CAMERA_RATE = sa.text("""
    UPDATE llm_model_pricing p
       SET video_input_unit_price = NULL, updated_at = NOW()
      FROM llm_models m
     WHERE m.id = p.model_id
       AND m.model_name = :model_name
       AND p.is_active
       AND p.pricing_unit = CAST(:unit AS pricing_unit_enum)
       AND p.video_input_unit_price = CAST(:rate AS numeric)
    """)


def rate_params(model_name: str, camera: CameraRate) -> dict[str, str]:
    """The bind parameters of one camera rate.

    Args:
        model_name: The model the rate prices.
        camera: The rate and the unit it was read in.

    Returns:
        The parameters both statements take.
    """
    return {"model_name": model_name, "rate": camera.rate, "unit": camera.unit}


def upgrade() -> None:
    """State the camera rate of every live tariff that stated none."""
    bind = op.get_bind()
    for name, camera in CAMERA_RATES.items():
        written = bind.execute(SET_CAMERA_RATE, rate_params(name, camera)).rowcount
        logger.info("live camera rate: %s rows written=%d", name, written)


def downgrade() -> None:
    """Take back the rates this revision wrote; a rate typed since stands."""
    bind = op.get_bind()
    for name, camera in CAMERA_RATES.items():
        bind.execute(CLEAR_CAMERA_RATE, rate_params(name, camera))
