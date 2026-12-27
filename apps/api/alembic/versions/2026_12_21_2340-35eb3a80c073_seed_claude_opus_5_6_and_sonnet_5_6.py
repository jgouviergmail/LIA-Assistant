"""Carry Claude Opus 5.6 and Claude Sonnet 5.6 to upgraded instances.

Revision ID: 35eb3a80c073
Revises: 22910f87dbba
Create Date: 2026-12-21 23:40:00.000000

Read on 2026-12-21 on Anthropic's own pages, with no paid call: the models overview,
both models' migration guides, the thinking, effort, structured outputs and tool search
references, and the pricing page.

Both take 1M tokens in and 128K out, text and images in. Adaptive thinking is always on
(``disabled``, ``between_tools`` and a budget are 400s, on the Sonnet too: no ``none`` on
the ladder), with five effort levels and ``medium`` unasked. Sampling and a forced
``tool_choice`` are refused, and a thinking block is bound to its conversation on every
account (``core/claude_surface.py``, the Opus 5.5 row). The tool search tool names both,
so their tools are declared deferred (ADR-404).

The tariffs are the page's list prices, USD per million tokens (input / cache read /
output): 4 / 0.20 / 20 for Opus 5.6, 2 / 0.10 / 10 for Sonnet 5.6 -- the 5.5 pair's. The
whole 1M window is billed at this one rate, and no introductory rate is published. The
batch discount is not expressed, at the owner's request: LIA sends no batch.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's tariff rules:

* a catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands -- and its
  provenance is ``verified``: every capability was read on the vendor's pages;
* a tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same row.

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
revision: str = "35eb3a80c073"
down_revision: str | None = "22910f87dbba"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendor's pages were read, and the seed bundle's rows' date.
EFFECTIVE_FROM = "2026-12-21T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)
PRICING_UNIT = "per_1m_tokens"
#: Read on the vendor's pages (see the module docstring).
PROVENANCE = "verified"
#: Named by the tool search tool's compatibility table; the bundle says it apart from
#: its VALUES rows, like every model's (ADR-404).
SUPPORTS_DEFERRED_TOOLS = True


class Tariff(NamedTuple):
    """One token tariff, USD per million tokens (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str


#: What the vendor publishes of both models alike, column names the seed's.
_SHARED: dict[str, Any] = {
    "provider": "anthropic",
    "max_input_tokens": 1_000_000,
    "max_output_tokens": 128_000,
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": True,
    "is_reasoning_model": True,
    # A non-default value is a 400, like on every Claude row from Opus 4.7 on; top_p
    # never reaches a Claude model (the adapter drops it).
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "kind": "chat",
    # No ``none``: thinking cannot be switched off.
    "reasoning_enum_values": ["low", "medium", "high", "xhigh", "max"],
    "reasoning_doc_i18n_key": "anthropic_always_on",
    "is_active": True,
}

#: One entry per model.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {**_SHARED, "model_name": "claude-opus-5-6"},
    {**_SHARED, "model_name": "claude-sonnet-5-6"},
)

#: The models' tariffs -- the seed bundle's rows.
TARIFFS: dict[str, Tariff] = {
    "claude-opus-5-6": Tariff("4", "0.20", "20"),
    "claude-sonnet-5-6": Tariff("2", "0.10", "10"),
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
        reasoning_doc_i18n_key, is_active, capability_provenance,
        supports_deferred_tools
    ) VALUES (
        gen_random_uuid(), NOW(), NOW(),
        :provider, :model_name, :max_input_tokens, :max_output_tokens,
        :supports_tools, :supports_structured_output, :supports_strict_mode,
        :supports_streaming, :supports_vision, :is_reasoning_model,
        :supports_temperature, :supports_top_p, :supports_frequency_penalty,
        :supports_presence_penalty, CAST(:kind AS llm_model_kind_enum),
        CAST(:reasoning_enum_values AS jsonb), :reasoning_doc_i18n_key, :is_active,
        CAST(:capability_provenance AS llm_capability_provenance_enum),
        :supports_deferred_tools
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

#: Downgrade: retire the tariffs this migration dated.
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
        The row with its ladder serialised, its provenance and its tool capacity added.
    """
    return {
        **row,
        "reasoning_enum_values": json.dumps(row["reasoning_enum_values"]),
        "capability_provenance": PROVENANCE,
        "supports_deferred_tools": SUPPORTS_DEFERRED_TOOLS,
    }


def tariff_params(model_name: str, tariff: Tariff) -> dict[str, Any]:
    """The bind parameters of one tariff.

    Args:
        model_name: The model the tariff prices.
        tariff: Its three prices.

    Returns:
        The parameters the tariff statements take.
    """
    return {
        "model_name": model_name,
        "input_price": tariff.input,
        "cached_price": tariff.cached,
        "output_price": tariff.output,
        "unit": PRICING_UNIT,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add each model where unknown, and price it where it has no active tariff."""
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info(
        "claude opus 5.6 and sonnet 5.6: %d catalogue rows added, %d tariffs set", added, priced
    )


def downgrade() -> None:
    """Retire the tariffs this migration dated; the catalogue rows stay.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
