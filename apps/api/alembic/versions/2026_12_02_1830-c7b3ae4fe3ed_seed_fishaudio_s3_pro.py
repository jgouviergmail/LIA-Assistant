"""Carry Fish Audio S3 Pro to upgraded instances.

Revision ID: c7b3ae4fe3ed
Revises: 3cb8a9b75bd0
Create Date: 2026-12-02 18:30:00.000000

Read on 2026-12-02 on the vendor's own pages (docs.fish.audio), with no paid
call: the pricing table lists ``s3-pro`` -- « recommended », released that day
-- at 15 USD per million UTF-8 bytes, the S2 models' price, and the API's
``model`` header takes it. Encoded like every Fish Audio synthesis row of the
bundle (ADR-345): ``per_1m_tokens``, the billed unit -- bytes, which the
``fishaudio`` voice family counts -- on the input axis. The vendor states no
request length, so the row keeps the column's default window and stays
``declared``: nothing invented.

No free S3 model exists: the header's enum names none, and a name the API does
not know « falls back to s2.1-pro », which serves and bills it.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the row travels here, under this repository's tariff rules:

* the catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands;
* the tariff is inserted only when the model has NO active tariff, dated like
  the bundle's own row so a fresh install, where this runs first, lands on the
  same row.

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
revision: str = "c7b3ae4fe3ed"
down_revision: str | None = "3cb8a9b75bd0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendor's pages were read, and the seed bundle's row's date.
EFFECTIVE_FROM = "2026-12-02T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

S3_PRO = "s3-pro"


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str
    unit: str


#: The catalogue row, column names the seed's: the shape of every Fish Audio
#: synthesis row (the column default window, one output unit, streaming).
CATALOGUE_ROW: dict[str, Any] = {
    "provider": "fishaudio",
    "model_name": S3_PRO,
    "max_input_tokens": 8_192,
    "max_output_tokens": 1,
    "supports_tools": False,
    "supports_structured_output": False,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": False,
    "is_reasoning_model": False,
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "kind": "tts",
    "reasoning_enum_values": None,
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: Nobody vouches for the window: it is the column's default, not the vendor's.
PROVENANCE = "declared"

#: The tariff -- the seed bundle's row: 15 USD per million UTF-8 bytes.
TARIFF = Tariff("15", None, "0", "per_1m_tokens")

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

#: The tariff, only where the model has none active; a row a downgrade retired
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


def model_params() -> dict[str, Any]:
    """The bind parameters of the catalogue row.

    Returns:
        The row with its provenance added.
    """
    return {**CATALOGUE_ROW, "capability_provenance": PROVENANCE}


def tariff_params() -> dict[str, Any]:
    """The bind parameters of the tariff.

    Returns:
        The parameters the tariff statements take.
    """
    return {
        "model_name": S3_PRO,
        "input_price": TARIFF.input,
        "cached_price": TARIFF.cached,
        "output_price": TARIFF.output,
        "unit": TARIFF.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add the model where unknown, and price it where it has no active tariff."""
    bind = op.get_bind()
    added = bind.execute(INSERT_MODEL, model_params()).rowcount
    priced = bind.execute(INSERT_TARIFF, tariff_params()).rowcount
    logger.info("s3-pro: %d catalogue row added, %d tariff set", added, priced)


def downgrade() -> None:
    """Retire the tariff this migration dated; the catalogue row stays.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    op.get_bind().execute(
        RETIRE_TARIFF, {"model_name": S3_PRO, "effective_from": EFFECTIVE_FROM_AT}
    )
