"""An image and video input rate on a tariff, and the live models that see priced.

Revision ID: c63f9e1ad2b8
Revises: b52e8dafc3c7
Create Date: 2026-12-04 12:00:00.000000

A live session may now offer the person's camera (ADR-299 amendment 2026-12-04):
the model reads one image a second at most, and the provider counts those images
in tokens billed at a rate of their own, beside the text and audio rates. The
tariff row could not say it: one nullable column joins ``llm_model_pricing``,
``video_input_unit_price``, in USD per 1M tokens (``per_1m_tokens`` only). NULL
means « no image rate declared » — every existing row — and a session whose
tariff declares none never offers the camera: the meter could not price what it
sends, and the person's spend ceiling could not be enforced (ADR-185).

The rate of the live models the vendor publishes is then set on their ACTIVE
tariff, read on 2026-12-04 from ai.google.dev/gemini-api/docs/pricing:

* Gemini 3.8 Live and 3.8 Live Extended Thinking: 1.00 per 1M image/video input
  tokens;
* Gemini 2.5 Flash native audio (three names of one model): 3.00, the price its
  list gives « audio / video ».

Gemini 3.1 Flash Live Preview is priced the same by the vendor, but was shut
down on 2026-11-17 and no capability row of LIA says it sees: a rate set for it
would price images nothing can send (the guard holds every rate to a model the
provider declares seeing).

Only where the column is NULL: the column is new, so no value an administrator
typed can stand there yet, and a replayed upgrade changes nothing. The row is
updated in place rather than versioned — nothing was ever counted against an
image rate, so no past cost moves. The reference seed bundle writes the same
values; a guard test holds the two equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c63f9e1ad2b8"
down_revision: str | None = "b52e8dafc3c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

_VIDEO_INPUT_COMMENT = (
    "Image and video input unit price in USD (NULL if the model bills no image at a rate "
    "of its own; per_1m_tokens only)"
)

#: The image and video input rate of every live model that sees, by model name.
VIDEO_RATES: dict[str, float] = {
    "gemini-3.8-live": 1.0,
    "gemini-3.8-live-extended-thinking": 1.0,
    "gemini-2.5-flash-native-audio-preview-09-2025": 3.0,
    "gemini-2.5-flash-native-audio-preview-12-2025": 3.0,
    "gemini-2.5-flash-native-audio-latest": 3.0,
}

_SET_VIDEO_RATE = sa.text("""
    UPDATE llm_model_pricing p
       SET video_input_unit_price = :rate, updated_at = NOW()
      FROM llm_models m
     WHERE m.id = p.model_id
       AND m.model_name = :model_name
       AND p.is_active
       AND p.pricing_unit = CAST('per_1m_tokens' AS pricing_unit_enum)
       AND p.video_input_unit_price IS NULL
    """)


def upgrade() -> None:
    """Add the image rate column, then price the live models that see."""
    op.add_column(
        "llm_model_pricing",
        sa.Column(
            "video_input_unit_price",
            sa.DECIMAL(precision=10, scale=6),
            nullable=True,
            comment=_VIDEO_INPUT_COMMENT,
        ),
    )
    bind = op.get_bind()
    for model_name, rate in VIDEO_RATES.items():
        written = bind.execute(_SET_VIDEO_RATE, {"model_name": model_name, "rate": rate}).rowcount
        logger.info("live video pricing: %s rows written=%d", model_name, written)


def downgrade() -> None:
    """Drop the image rate: every live session stops offering the camera."""
    op.drop_column("llm_model_pricing", "video_input_unit_price")
