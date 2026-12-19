"""Carry Jev 1.16 to upgraded instances.

Revision ID: 511082d5b06a
Revises: 054a81f4e24f
Create Date: 2026-12-18 13:20:00.000000

Read on 2026-12-18 on the vendor's own pages, with no paid call:

* TypeSafe -- docs.typesafe.ai/models and its model changelog, typesafe.ai/pricing,
  and the public description of the API (api.typesafe.ai/openapi.json).
  ``jev-1.16.0``, released on 2026-12-16: the native decision contract Jev 1.14
  answers, unchanged (one state, named Choice, Noul and Score questions, the
  token usage), 64K tokens per request and 32K per question, text in. Images and
  the 262K long context stay behind opt-in headers the native client never
  sends, so the row declares neither. The vendor's first « LTSafe » model: a
  lifespan guaranteed through 2028-12-16, and twelve months' notice before any
  retirement. Standard rate: 0.042 USD per million input tokens, output free --
  every Jev model's. Its launch rate (half of it, through 2026-12-31 UTC) is
  deliberately not applied, at the owner's request.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the row travels here, under this repository's tariff rules:

* the catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands;
* the tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same
  row.

No stored slot is retargeted: the model a decision slot runs is its
administrator's word where one is stored, the code's default elsewhere. A
threshold holds for the version it was read on, so the default and the gates
move together, in the code (``llm_config/constants.py``, ``jev_gates.py``).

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
revision: str = "511082d5b06a"
down_revision: str | None = "054a81f4e24f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendor's pages were read, and the seed bundle's row's date.
EFFECTIVE_FROM = "2026-12-18T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

JEV_1_16 = "jev-1.16.0"


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (None: no such price declared)."""

    input: str
    cached: str | None
    output: str
    unit: str = "per_1m_tokens"


#: One entry per model, column names the seed's. A native decision model: no chat
#: capability, and one output token as a catalogue placeholder the transport never
#: sends as a budget.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {
        "provider": "typesafe",
        "model_name": JEV_1_16,
        # The per-question context: the state plus any ONE question.
        "max_input_tokens": 32_000,
        "max_output_tokens": 1,
        "supports_tools": False,
        "supports_structured_output": False,
        "supports_strict_mode": False,
        "supports_streaming": False,
        "supports_vision": False,
        "is_reasoning_model": False,
        "supports_temperature": False,
        "supports_top_p": False,
        "supports_frequency_penalty": False,
        "supports_presence_penalty": False,
        "kind": "decision",
        "reasoning_enum_values": None,
        "reasoning_doc_i18n_key": None,
        "is_active": True,
    },
)

#: Who vouches for the row: a person read its every capability on the vendor's pages.
PROVENANCE: dict[str, str] = {JEV_1_16: "verified"}

#: The model's tariff -- the seed bundle's row.
TARIFFS: dict[str, Tariff] = {JEV_1_16: Tariff("0.042", None, "0")}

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
        The row with its provenance added.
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
        "unit": tariff.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add the model where unknown, and price it where it has no active tariff."""
    bind = op.get_bind()
    added = sum(bind.execute(INSERT_MODEL, model_params(row)).rowcount for row in CATALOGUE_ROWS)
    priced = sum(
        bind.execute(INSERT_TARIFF, tariff_params(name, tariff)).rowcount
        for name, tariff in TARIFFS.items()
    )
    logger.info("jev-1.16.0: %d catalogue row added, %d tariff set", added, priced)


def downgrade() -> None:
    """Retire the tariff this migration dated; the catalogue row stays.

    The catalogue row is not deleted: an administrator may have set a slot on it
    since, and deactivating a referenced model is the trap ADR-244 names. Without
    an active tariff a decision slot set on it reads ``missing_price`` and hands
    back to the existing processing: the code this downgrade returns to holds no
    threshold read on this version.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
