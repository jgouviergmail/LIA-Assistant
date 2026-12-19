"""Carry gpt-transcribe and the rename of s2.1-pro-free to s3-pro-free to upgraded instances.

Revision ID: 5c1d8e3a7b29
Revises: 7f3e2b9c5d14
Create Date: 2026-12-17 05:00:00.000000

Read on 2026-12-17 on the vendors' own pages, with no paid call:

* OpenAI -- developers.openai.com/api/docs/models/gpt-transcribe, the
  transcription guide and the deprecations page. ``gpt-transcribe`` is « the
  recommended model for transcribing recorded speech », 0.0045 USD per minute.
  ``whisper-1``, ``gpt-4o-transcribe``, ``gpt-4o-mini-transcribe`` and
  ``gpt-4o-transcribe-diarize`` are deprecated and shut down on 2027-02-26, each
  replaced by « gpt-live-transcribe or gpt-transcribe »; the last one alone labels
  speakers, and no current model does. Production retired both 4o rows on
  2026-12-11.
* Fish Audio -- docs.fish.audio, the changelog (« Fish Audio S3 Pro Free »,
  2026-12-02), the pricing page and the TTS reference: ``s3-pro-free`` is « the
  same model as S3 Pro at $0 », under fair-use limits, and « It replaces
  s2.1-pro-free »: « Update requests that send model: s2.1-pro-free to model:
  s3-pro-free ». Production made that very rename by hand on 2026-12-15, its two
  speech slots with it.

Two writes, each conditioned so an administered value stands:

* ``gpt-transcribe``: a catalogue row only when the model is unknown, a tariff
  only when it has no active one, dated like the seed bundle's own row;
* the rename: the ``s2.1-pro-free`` row takes the name ``s3-pro-free`` (its
  tariffs follow it, keyed by id) only where no ``s3-pro-free`` row exists, and
  then every slot naming the old name names the new one -- a slot left on a name
  the catalogue no longer holds would point nowhere (ADR-244).

A guard test holds the seed bundle and these values equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c1d8e3a7b29"
down_revision: str | None = "7f3e2b9c5d14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendors' pages were read, and the seed bundle's row's date.
EFFECTIVE_FROM = "2026-12-17T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

GPT_TRANSCRIBE = "gpt-transcribe"

#: A model the vendor replaced under a new name, the old name first.
RENAMED: dict[str, str] = {"s2.1-pro-free": "s3-pro-free"}


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str
    unit: str


#: The shape of every remote transcription row of the seed: the chat columns are
#: placeholders no reader consults for an ``audio`` model.
CATALOGUE_ROW: dict[str, Any] = {
    "provider": "openai",
    "model_name": GPT_TRANSCRIBE,
    "max_input_tokens": 1,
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
    "kind": "audio",
    "reasoning_enum_values": None,
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}
#: No window or capability is vouched for: a transcription row has none to read.
PROVENANCE = "declared"
#: Its tariff -- the seed bundle's row.
TARIFF = Tariff("0.0045", None, "0", "per_audio_minute")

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

#: The old row takes the new name, unless the new name is already a row of its own.
RENAME_MODEL = sa.text("""
    UPDATE llm_models
       SET model_name = :new_name, updated_at = NOW()
     WHERE model_name = :old_name
       AND NOT EXISTS (SELECT 1 FROM llm_models WHERE model_name = :new_name)
    """)

#: A slot follows the rename once no row answers to the old name.
RENAME_SLOTS = sa.text("""
    UPDATE llm_config_overrides
       SET model = :new_name, updated_at = NOW()
     WHERE model = :old_name
       AND NOT EXISTS (SELECT 1 FROM llm_models WHERE model_name = :old_name)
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
        "model_name": GPT_TRANSCRIBE,
        "input_price": TARIFF.input,
        "cached_price": TARIFF.cached,
        "output_price": TARIFF.output,
        "unit": TARIFF.unit,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add gpt-transcribe where unknown and priced nowhere; rename the free Fish model."""
    bind = op.get_bind()
    added = bind.execute(INSERT_MODEL, model_params()).rowcount
    priced = bind.execute(INSERT_TARIFF, tariff_params()).rowcount
    renamed = slots = 0
    for old_name, new_name in RENAMED.items():
        names = {"old_name": old_name, "new_name": new_name}
        renamed += bind.execute(RENAME_MODEL, names).rowcount
        slots += bind.execute(RENAME_SLOTS, names).rowcount
    logger.info(
        "gpt-transcribe: %d catalogue row added, %d tariff set; "
        "s2.1-pro-free: %d row renamed s3-pro-free, %d slot(s) moved",
        added,
        priced,
        renamed,
        slots,
    )


def downgrade() -> None:
    """Retire the tariff this migration dated; the rows and the rename stay.

    A catalogue row is not deleted and a name is not given back: an
    administrator may have configured a slot on either since, and a slot left
    on a name the catalogue no longer holds is the trap ADR-244 names.
    """
    op.get_bind().execute(
        RETIRE_TARIFF, {"model_name": GPT_TRANSCRIBE, "effective_from": EFFECTIVE_FROM_AT}
    )
