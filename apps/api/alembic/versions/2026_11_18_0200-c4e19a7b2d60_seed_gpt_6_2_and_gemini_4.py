"""Carry GPT-6.2 Astra and Sol, Gemini 4 Carbon and Hydrogen to upgraded instances.

Revision ID: c4e19a7b2d60
Revises: b3e7619a0f52
Create Date: 2026-11-18 02:00:00.000000

Read on 2026-11-18 on the vendors' own pages, with no paid call:

* OpenAI -- developers.openai.com/api/docs/models/gpt-6.2-astra and
  /gpt-6.2-sol (released 2026-11-17), the pricing page, the reasoning and
  prompt-caching guides. Both models: a 1 050 000-token window, 922 000 of input
  and 128 000 of output, text and image in, streaming, function calling and
  structured outputs; « The API rejects requests that set reasoning effort to
  none », and no page lists ``minimal``, so the ladder is low to max. Standard
  short-context list prices, none of them introductory: Astra 8 / 0.40 / 40,
  Sol 2 / 0.10 / 10 USD per million tokens (the cache read is 0.05x the input).
* Google -- ai.google.dev/gemini-api/docs/models/gemini-4-carbon and
  /gemini-4-hydrogen, their « What's new » pages, the thinking guide and the
  pricing page. Argon's shape: one 1 048 576-token window shared by input,
  thinking and output, a 65 536-token synchronous output, temperature, top_p and
  top_k ignored, thinking that cannot be switched off. Carbon thinks
  low/medium/high; Hydrogen adds ``xhigh``, which the pinned SDK cannot send
  (``thinking_level`` is typed minimal..high), so its row offers low/medium/high.
  Carbon's tariff is its REGULAR rate, 4 / 0.20 / 20 « starting December 1,
  2026 », applied now like Argon's (the owner's rule: no introductory price);
  Hydrogen publishes none, 1.50 / 0.075 / 7.50.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's tariff rules:

* a catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands -- and its
  provenance is ``verified``: a person read every capability on the vendor's
  pages;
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
revision: str = "c4e19a7b2d60"
down_revision: str | None = "b3e7619a0f52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendors' pages were read, and the seed bundle's rows' date.
EFFECTIVE_FROM = "2026-11-18T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)
PRICING_UNIT = "per_1m_tokens"
#: Read by a person on the vendors' pages (see the module docstring).
PROVENANCE = "verified"


class Tariff(NamedTuple):
    """One token tariff, USD per million tokens (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str


#: The capabilities both GPT-6.2 models share; only the name differs.
_GPT_6_2: dict[str, Any] = {
    "provider": "openai",
    "max_input_tokens": 922_000,
    "max_output_tokens": 128_000,
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": True,
    "supports_streaming": True,
    "supports_vision": True,
    "is_reasoning_model": True,
    # Like every GPT-6 row: a model that always reasons takes no sampling.
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "kind": "chat",
    # No ``none``: « The API rejects requests that set reasoning effort to none ».
    "reasoning_enum_values": ["low", "medium", "high", "xhigh", "max"],
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: The capabilities both Gemini 4 models share with Argon; only the name differs.
_GEMINI_4: dict[str, Any] = {
    "provider": "gemini",
    "max_input_tokens": 1_048_576,
    "max_output_tokens": 65_536,
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": True,
    "is_reasoning_model": True,
    # « Remove temperature, top_p, and top_k from your requests. If provided,
    # they are ignored » (a 400 out of range on Hydrogen).
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "kind": "chat",
    # Hydrogen's ``xhigh`` is left out: the pinned SDK cannot send it.
    "reasoning_enum_values": ["low", "medium", "high"],
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: One entry per model, column names the seed's.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {**_GPT_6_2, "model_name": "gpt-6.2-astra"},
    {**_GPT_6_2, "model_name": "gpt-6.2-sol"},
    {**_GEMINI_4, "model_name": "gemini-4-carbon"},
    {**_GEMINI_4, "model_name": "gemini-4-hydrogen"},
)

#: Each model's tariff -- the seed bundle's row.
TARIFFS: dict[str, Tariff] = {
    "gpt-6.2-astra": Tariff("8", "0.40", "40"),
    "gpt-6.2-sol": Tariff("2", "0.10", "10"),
    "gemini-4-carbon": Tariff("4", "0.20", "20"),
    "gemini-4-hydrogen": Tariff("1.50", "0.075", "7.50"),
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
        "capability_provenance": PROVENANCE,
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
    """Add the four models where unknown, and price each where it has no active tariff."""
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info("gpt-6.2 and gemini 4: %d catalogue rows added, %d tariffs set", added, priced)


def downgrade() -> None:
    """Retire the tariffs this migration dated; the catalogue rows stay.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
