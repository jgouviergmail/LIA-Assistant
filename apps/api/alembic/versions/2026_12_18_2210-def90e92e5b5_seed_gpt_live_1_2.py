"""Carry GPT-Live-1.2 to upgraded instances, its camera priced by the minute.

Revision ID: def90e92e5b5
Revises: 511082d5b06a
Create Date: 2026-12-18 22:10:00.000000

Read on 2026-12-18 on OpenAI's own pages, with no paid call:
developers.openai.com/api/docs/models/gpt-live-1.2, the pricing page
(« Live session duration »), the latency-and-cost guide and the WebRTC guide.
A full-duplex voice model released that day: audio, text and video in, audio and
text out, streaming and function calling, served by ``/v1/live/sessions`` like
GPT-Live-1.1. Its page states no token limit (the conversations guide gives a
GPT-Live session a 128 000-token window, no output limit anywhere), so the row
keeps the catalogue's defaults and stays ``declared``, like GPT-Live-1.1's. A
session is billed by its duration, per second: 0.05 USD per ACTIVE minute, and
« $0.07 per minute while sharing video » -- « the $0.07 per minute video rate
includes $0.05 for audio and $0.02 for video. The extra $0.02 applies only while
the caller shares video ». The 0.02 standby rate applies to a WebRTC session
whose inference is paused, which LIA never holds (ADR-329): not expressed.

The camera's minute is the first image rate stated in a TIME unit: the column's
meaning now follows the tariff's unit (ADR-299 amendment 2026-12-18), which its
comment says from here on.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the row travels here, under this repository's tariff rules:

* the catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands;
* the tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same
  row; the camera's rate travels in that same row, so a price an administrator
  already set is never completed behind their back.

A guard test holds the bundle and these values equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "def90e92e5b5"
down_revision: str | None = "511082d5b06a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendor's pages were read, and the seed bundle's row's date.
EFFECTIVE_FROM = "2026-12-18T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

GPT_LIVE_1_2 = "gpt-live-1.2"

#: The image and video column's comment before and after this revision.
VIDEO_COMMENT_BEFORE = (
    "Image and video input unit price in USD (NULL if the model bills no image at a rate "
    "of its own; per_1m_tokens only)"
)
VIDEO_COMMENT_AFTER = (
    "Image and video input unit price in USD (NULL if the model bills no image "
    "at a rate of its own; semantic = pricing_unit: per 1M image tokens, or per "
    "minute/hour of shared video)"
)


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (None: no such price declared)."""

    input: str
    cached: str | None
    output: str
    video_input: str | None
    unit: str


#: The model's catalogue row, column names the seed's.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {
        "provider": "openai",
        "model_name": GPT_LIVE_1_2,
        # No published output limit: the catalogue's defaults, which no reader
        # consults for a live model (a session runs on the person's key, in the browser).
        "max_input_tokens": 8_192,
        "max_output_tokens": 4_096,
        "supports_tools": True,
        "supports_structured_output": False,
        "supports_strict_mode": False,
        "supports_streaming": True,
        # « Input modalities: audio, text, video ».
        "supports_vision": True,
        "is_reasoning_model": False,
        "supports_temperature": False,
        "supports_top_p": False,
        "supports_frequency_penalty": False,
        "supports_presence_penalty": False,
        # Required by no slot: a live model is never offered to a chat or STT slot.
        "kind": "realtime",
        "reasoning_enum_values": None,
        "reasoning_doc_i18n_key": None,
        "is_active": True,
    },
)

#: Who vouches for the row: nobody, its window is the catalogue's default.
PROVENANCE: dict[str, str] = {GPT_LIVE_1_2: "declared"}

#: The model's tariff -- the seed bundle's row and the bundle's camera block.
TARIFFS: dict[str, Tariff] = {
    GPT_LIVE_1_2: Tariff("0.05", None, "0", "0.02", "per_audio_minute"),
}

#: ``id`` and the timestamps are written explicitly: the ORM declares only
#: client-side defaults for them, so a schema built from the models (the
#: integration tests') has no server default to fall back on.
INSERT_MODEL = sa.text("""
    INSERT INTO llm_models (
        id, created_at, updated_at,
        provider, model_name, max_input_tokens, max_output_tokens,
        supports_tools, supports_structured_output, supports_strict_mode,
        supports_streaming, supports_vision, is_reasoning_model,
        supports_temperature, supports_top_p, supports_frequency_penalty,
        supports_presence_penalty, kind, reasoning_enum_values,
        reasoning_doc_i18n_key, is_active, capability_provenance
    ) VALUES (
        gen_random_uuid(), NOW(), NOW(),
        :provider, :model_name, :max_input_tokens, :max_output_tokens,
        :supports_tools, :supports_structured_output, :supports_strict_mode,
        :supports_streaming, :supports_vision, :is_reasoning_model,
        :supports_temperature, :supports_top_p, :supports_frequency_penalty,
        :supports_presence_penalty, CAST(:kind AS llm_model_kind_enum),
        CAST(:reasoning_enum_values AS jsonb), :reasoning_doc_i18n_key, :is_active,
        CAST(:capability_provenance AS llm_capability_provenance_enum)
    )
    ON CONFLICT (model_name) DO NOTHING
    """)

#: The model's tariff, only where it has none active; a row a downgrade retired
#: comes back rather than a second one being inserted.
INSERT_TARIFF = sa.text("""
    INSERT INTO llm_model_pricing (
        id, model_id, input_unit_price, cached_input_unit_price, output_unit_price,
        video_input_unit_price, pricing_unit, effective_from, is_active,
        created_at, updated_at
    )
    SELECT gen_random_uuid(), m.id, CAST(:input_price AS numeric),
           CAST(:cached_price AS numeric), CAST(:output_price AS numeric),
           CAST(:video_input_price AS numeric),
           CAST(:unit AS pricing_unit_enum), :effective_from,
           true, NOW(), NOW()
      FROM llm_models m
     WHERE m.model_name = :model_name
       AND NOT EXISTS (
           SELECT 1 FROM llm_model_pricing p WHERE p.model_id = m.id AND p.is_active
       )
    ON CONFLICT (model_id, effective_from) DO UPDATE
       SET is_active = true, updated_at = NOW()
    """)

#: Downgrade: retire the tariff this migration dated.
RETIRE_TARIFF = sa.text("""
    UPDATE llm_model_pricing p
       SET is_active = false, updated_at = NOW()
      FROM llm_models m
     WHERE m.id = p.model_id
       AND m.model_name = :model_name
       AND p.effective_from = :effective_from
       AND p.is_active
    """)


def model_params(row: dict[str, Any]) -> dict[str, Any]:
    """The bind parameters of one catalogue row.

    Args:
        row: An entry of :data:`CATALOGUE_ROWS`.

    Returns:
        The row with its provenance added (no ladder to serialise).
    """
    return {**row, "capability_provenance": PROVENANCE[row["model_name"]]}


def tariff_params(model_name: str, tariff: Tariff) -> dict[str, Any]:
    """The bind parameters of one tariff.

    Args:
        model_name: The model the tariff prices.
        tariff: Its prices and unit.

    Returns:
        The parameters the tariff statements take.
    """
    return {
        "model_name": model_name,
        "input_price": tariff.input,
        "cached_price": tariff.cached,
        "output_price": tariff.output,
        "video_input_price": tariff.video_input,
        "unit": tariff.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def _comment_video_column(comment: str, existing: str) -> None:
    """Say what the image and video column means, in the schema itself."""
    op.alter_column(
        "llm_model_pricing",
        "video_input_unit_price",
        existing_type=sa.DECIMAL(precision=10, scale=6),
        existing_nullable=True,
        comment=comment,
        existing_comment=existing,
    )


def upgrade() -> None:
    """Say the column's new meaning, add the model where unknown, price it where unpriced."""
    _comment_video_column(VIDEO_COMMENT_AFTER, VIDEO_COMMENT_BEFORE)
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info("gpt-live-1.2: %d catalogue rows added, %d tariffs set", added, priced)


def downgrade() -> None:
    """Retire the tariff this migration dated and restore the column's comment.

    The catalogue row is not deleted: an administrator may have chosen it on a
    live connector since, and deactivating a referenced model is the trap
    ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
    _comment_video_column(VIDEO_COMMENT_BEFORE, VIDEO_COMMENT_AFTER)
