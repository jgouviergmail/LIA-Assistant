"""Carry GPT-Live-1.1 and Gemini 4 Neon to upgraded instances.

Revision ID: 3cb8a9b75bd0
Revises: 334305640562
Create Date: 2026-12-02 16:00:00.000000

Read on 2026-12-02 on the vendors' own pages, with no paid call:

* OpenAI -- developers.openai.com/api/docs/models/gpt-live-1.1 and the pricing
  page. A full-duplex voice model: audio and text in and out, no image,
  streaming and function calling, no structured outputs. The page states no
  token limit, so the row keeps the catalogue's defaults and stays ``declared``,
  like ``gpt-live-1``'s. A session is billed by its duration, per second: 0.05
  USD per ACTIVE minute; the 0.02 standby rate applies to a WebRTC session whose
  inference is paused, which LIA never holds -- its standby keeps no provider
  connection (ADR-329) -- so it is not expressed.
* Google -- aistudio.google.com/docs/models/gemini-4-neon, its « What's new »
  page and the pricing page. Hydrogen's shape: one 1 048 576-token window shared
  by input, thinking and output, a 65 536-token synchronous output, temperature,
  top_p and top_k ignored, thinking that cannot be switched off, ``minimal``
  refused, ``high`` unasked. It accepts ``xhigh``, which the pinned SDK cannot
  send (``thinking_level`` is typed minimal..high), so its row offers
  low/medium/high. Paid tier only, no introductory rate: 3 / 0.15 / 15.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's tariff rules:

* a catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands -- with the
  provenance the seed gives it: ``verified`` where a person read every
  capability on the vendor's pages, ``declared`` where the vendor publishes no
  window;
* a tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same
  row.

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
revision: str = "3cb8a9b75bd0"
down_revision: str | None = "334305640562"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendors' pages were read, and the seed bundle's rows' date.
EFFECTIVE_FROM = "2026-12-02T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

GPT_LIVE_1_1 = "gpt-live-1.1"
GEMINI_4_NEON = "gemini-4-neon"


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str
    unit: str


#: One entry per model, column names the seed's.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {
        "provider": "openai",
        "model_name": GPT_LIVE_1_1,
        # No published limit: the catalogue's defaults, which no reader consults
        # for a live model (a session runs on the person's key, in the browser).
        "max_input_tokens": 8_192,
        "max_output_tokens": 4_096,
        "supports_tools": True,
        "supports_structured_output": False,
        "supports_strict_mode": False,
        "supports_streaming": True,
        "supports_vision": False,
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
    {
        "provider": "gemini",
        "model_name": GEMINI_4_NEON,
        "max_input_tokens": 1_048_576,
        "max_output_tokens": 65_536,
        "supports_tools": True,
        "supports_structured_output": True,
        "supports_strict_mode": False,
        "supports_streaming": True,
        "supports_vision": True,
        "is_reasoning_model": True,
        # « Remove temperature, top_p, and top_k from requests. The server ignores
        # in-range custom values if sent. Out-of-range values return a 400 ».
        "supports_temperature": False,
        "supports_top_p": False,
        "supports_frequency_penalty": False,
        "supports_presence_penalty": False,
        "kind": "chat",
        # ``xhigh`` is left out: the pinned SDK cannot send it.
        "reasoning_enum_values": ["low", "medium", "high"],
        "reasoning_doc_i18n_key": None,
        "is_active": True,
    },
)

#: Who vouches for each row: a person read Neon's every capability, while
#: GPT-Live-1.1's window is the catalogue's default, not the vendor's.
PROVENANCE: dict[str, str] = {GPT_LIVE_1_1: "declared", GEMINI_4_NEON: "verified"}

#: Each model's tariff -- the seed bundle's row.
TARIFFS: dict[str, Tariff] = {
    GPT_LIVE_1_1: Tariff("0.05", None, "0", "per_audio_minute"),
    GEMINI_4_NEON: Tariff("3", "0.15", "15", "per_1m_tokens"),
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
        pricing_unit, effective_from, is_active, created_at, updated_at
    )
    SELECT gen_random_uuid(), m.id, CAST(:input_price AS numeric),
           CAST(:cached_price AS numeric), CAST(:output_price AS numeric),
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
        "unit": tariff.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add the two models where unknown, and price each where it has no active tariff."""
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info(
        "gpt-live-1.1 and gemini-4-neon: %d catalogue rows added, %d tariffs set", added, priced
    )


def downgrade() -> None:
    """Retire the tariffs this migration dated; the catalogue rows stay.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
