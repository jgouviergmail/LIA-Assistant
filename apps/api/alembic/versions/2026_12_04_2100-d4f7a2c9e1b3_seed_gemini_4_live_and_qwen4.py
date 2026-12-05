"""Carry Gemini 4 Live, Qwen4 Max and Qwen4 35B-A3B to upgraded instances.

Revision ID: d4f7a2c9e1b3
Revises: 2185e268af17
Create Date: 2026-12-04 21:00:00.000000

Read on 2026-12-04 on the vendors' own pages, with no paid call:

* Google -- aistudio.google.com/docs/models/gemini-4-live, the pricing page, the
  Live API's model comparison and « Thinking in the Live API ». A real-time audio
  model released on 2026-12-02 that replaces both 3.8 Live models: text, image,
  audio and video in, text and audio out, 131 072 tokens in and 65 536 out,
  function calling, no structured outputs, no context caching, thinking
  configurable. Paid tier: 3.8 Live's token prices (« Token pricing stays the
  same »), text 0.75 in and 4.50 out, audio 3.00 in and 12.00 out, image and
  video 1.00 in -- USD per 1M tokens.
* Alibaba Cloud -- alibabacloud.com/help/en/model-studio/qwen4-max,
  /qwen4-35b-a3b and /model-pricing, the Germany (Frankfurt) region at the Global
  deployment scope, the « Original prices » (no promotion; qwen4-max-preview's
  launch discount ended with it on 2026-11-25). One tier up to 1M input tokens,
  thinking and non-thinking alike: qwen4-max 1.413 in and 4.24 out, qwen4-35b-a3b
  0.057 in, 0.003 on an implicit cache hit and 0.339 out. Both have an implicit
  cache, so LIA marks nothing and a cached token is an implicit hit. qwen4-max's
  cache rate is left by its pages to the Model Studio console (« do not follow the
  generic ratios »): read there the same day at the Global scope's 1.413 / 4.24
  grid, an implicit hit costs 0.071, an explicit read the same.
  qwen4-max states its limits exactly (991 808 in, 131 072 out); qwen4-35b-a3b
  states « 991K » and « 128K », read in thousands so the row never claims more.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's tariff rules:

* a catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands -- as
  ``verified``: a person read the capabilities on the vendors' pages (but
  qwen4-35b-a3b's sampling flags, which its page does not list: they are the
  Qwen family's, and no request path reads them from the catalogue);
* a tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same
  row; Gemini 4 Live's audio pair and image rate travel in that same row, so a
  price an administrator already set is never completed behind their back.

A guard test holds the bundle and these values equal.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4f7a2c9e1b3"
down_revision: str | None = "2185e268af17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendors' pages were read, and the seed bundle's rows' date.
EFFECTIVE_FROM = "2026-12-04T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

GEMINI_4_LIVE = "gemini-4-live"
QWEN4_MAX = "qwen4-max"
QWEN4_35B_A3B = "qwen4-35b-a3b"


class Tariff(NamedTuple):
    """One tariff, USD per 1M tokens (None: no such price declared)."""

    input: str
    cached: str | None
    output: str
    audio_input: str | None = None
    audio_output: str | None = None
    video_input: str | None = None
    unit: str = "per_1m_tokens"


#: The Qwen4 rows share every capability column but their limits.
_QWEN4: dict[str, Any] = {
    "provider": "qwen",
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": True,
    "is_reasoning_model": True,
    "supports_temperature": True,
    "supports_top_p": True,
    # DashScope documents presence_penalty and no frequency penalty.
    "supports_frequency_penalty": False,
    "supports_presence_penalty": True,
    "kind": "chat",
    # The ``qwen`` family's ladder applies (enable_thinking + thinking_budget).
    "reasoning_enum_values": None,
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: One entry per model, column names the seed's.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {
        "provider": "gemini",
        "model_name": GEMINI_4_LIVE,
        "max_input_tokens": 131_072,
        "max_output_tokens": 65_536,
        "supports_tools": True,
        "supports_structured_output": False,
        "supports_strict_mode": False,
        "supports_streaming": True,
        "supports_vision": True,
        "is_reasoning_model": True,
        "supports_temperature": False,
        "supports_top_p": False,
        "supports_frequency_penalty": False,
        "supports_presence_penalty": False,
        # Required by no slot: a live model is never offered to a chat or STT slot.
        "kind": "realtime",
        # No level is offered: its deeper levels change the tool lifecycle
        # (domains/live/providers/gemini.py), so LIA runs its fast default mode.
        "reasoning_enum_values": None,
        "reasoning_doc_i18n_key": None,
        "is_active": True,
    },
    {**_QWEN4, "model_name": QWEN4_MAX, "max_input_tokens": 991_808, "max_output_tokens": 131_072},
    {
        **_QWEN4,
        "model_name": QWEN4_35B_A3B,
        "max_input_tokens": 991_000,
        "max_output_tokens": 128_000,
    },
)

#: A person read the three on the vendors' pages (the module docstring names the
#: one column family a page left unstated).
PROVENANCE: dict[str, str] = {
    GEMINI_4_LIVE: "verified",
    QWEN4_MAX: "verified",
    QWEN4_35B_A3B: "verified",
}

#: Each model's tariff -- the seed bundle's row, Gemini 4 Live's audio pair and
#: image rate those of the bundle's two blocks.
TARIFFS: dict[str, Tariff] = {
    GEMINI_4_LIVE: Tariff("0.75", None, "4.5", audio_input="3", audio_output="12", video_input="1"),
    QWEN4_MAX: Tariff("1.413", "0.071", "4.24"),
    QWEN4_35B_A3B: Tariff("0.057", "0.003", "0.339"),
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

#: A model's tariff, only where it has none active; a row a downgrade retired
#: comes back rather than a second one being inserted.
INSERT_TARIFF = sa.text("""
    INSERT INTO llm_model_pricing (
        id, model_id, input_unit_price, cached_input_unit_price, output_unit_price,
        audio_input_unit_price, audio_output_unit_price, video_input_unit_price,
        pricing_unit, effective_from, is_active, created_at, updated_at
    )
    SELECT gen_random_uuid(), m.id, CAST(:input_price AS numeric),
           CAST(:cached_price AS numeric), CAST(:output_price AS numeric),
           CAST(:audio_input_price AS numeric), CAST(:audio_output_price AS numeric),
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
        The row with its ladder serialised and its provenance added.
    """
    ladder = row["reasoning_enum_values"]
    return {
        **row,
        "reasoning_enum_values": None if ladder is None else json.dumps(ladder),
        "capability_provenance": PROVENANCE[row["model_name"]],
    }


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
        "audio_input_price": tariff.audio_input,
        "audio_output_price": tariff.audio_output,
        "video_input_price": tariff.video_input,
        "unit": tariff.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add the three models where unknown, and price each where it has no active tariff."""
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info("gemini-4-live and qwen4: %d catalogue rows added, %d tariffs set", added, priced)


def downgrade() -> None:
    """Retire the tariffs this migration dated; the catalogue rows stay.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
