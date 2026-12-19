"""Carry Gemini Live 1, Gemini Live Duplex 1 and Fish Audio Realtime1-Mini to upgraded instances.

Revision ID: 7f3e2b9c5d14
Revises: df366dd4c359
Create Date: 2026-12-17 03:00:00.000000

Read on 2026-12-17 on the vendors' own pages, with no paid call:

* Google -- aistudio.google.com/docs/models/gemini-live-1, the pricing page,
  « Thinking in the Live API », the Live API's capabilities, tools, session
  management and ephemeral-token guides. The stable production real-time model,
  released on 2026-12-16, the vendor's recommended upgrade from Gemini 4 Live and
  both 3.8 Live models: text, image, audio and video in, text and audio out,
  131 072 tokens in and 65 536 out, function calling, no structured outputs,
  implicit caching only, thinking configurable with Gemini 4 Live's two tool
  lifecycles. Served by ``BidiGenerateContent``. Paid tier: Gemini 4 Live's list
  prices -- text 0.75 in and 4.50 out, audio 3.00 in and 12.00 out, image and
  video 1.00 in -- and a cache read at a 95 % discount, 0.0375 on text, USD per
  1M tokens.
* Google -- aistudio.google.com/docs/models/gemini-live-duplex-1, its duplex
  guide and its model card (deepmind.google). A full-duplex model on ``v1beta``,
  served by the Live Interactions API ALONE: audio and 1 FPS video in, audio and
  transcripts out, asynchronous function calling, no structured outputs, thinking
  low/medium/high, « 64K » in and out (read in thousands so the row never claims
  more). Billed by the session's time, per second: 0.09 USD a minute with audio
  alone. Not expressed: the camera's 0.015 a minute on top, the thinking tokens
  (1.50 in, 7.50 out per 1M) and the standby minute the vendor announces.
* Fish Audio -- fish.audio/realtime1-mini, docs.fish.audio's Fish Realtime,
  realtime-mode and pricing pages. ``realtime-1-mini``, a full-duplex
  speech-to-speech model released on 2026-12-14: 1.20 USD per session hour on
  the Realtime API, billed per second. Its launch post states a 262K context and
  no output limit: the row keeps the catalogue's defaults and stays ``declared``.
  An agent in realtime mode is billed at the agents' conversation rate, which
  the vendor's record of the session states: this tariff prices none of them.

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's tariff rules:

* a catalogue row is inserted only when the model is unknown (``ON CONFLICT
  (model_name) DO NOTHING``) -- a row an administrator curated stands -- with the
  provenance the seed gives it;
* a tariff is inserted only when the model has NO active tariff, dated like the
  bundle's own row so a fresh install, where this runs first, lands on the same
  row; Gemini Live 1's audio pair and image rate travel in that same row, so a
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
revision: str = "7f3e2b9c5d14"
down_revision: str | None = "df366dd4c359"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendors' pages were read, and the seed bundle's rows' date.
EFFECTIVE_FROM = "2026-12-17T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)

GEMINI_LIVE_1 = "gemini-live-1"
GEMINI_LIVE_DUPLEX_1 = "gemini-live-duplex-1"
REALTIME_1_MINI = "realtime-1-mini"


class Tariff(NamedTuple):
    """One tariff, USD per ``unit`` (None: no such price declared)."""

    input: str
    cached: str | None
    output: str
    audio_input: str | None = None
    audio_output: str | None = None
    video_input: str | None = None
    unit: str = "per_1m_tokens"


#: The two Gemini live rows share every capability column but their limits.
_GEMINI_LIVE: dict[str, Any] = {
    "provider": "gemini",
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
    # No level is offered: Gemini Live 1's deeper levels change its tool lifecycle
    # (domains/live/providers/gemini.py), and no wire LIA speaks serves the duplex.
    "reasoning_enum_values": None,
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: One entry per model, column names the seed's.
CATALOGUE_ROWS: tuple[dict[str, Any], ...] = (
    {
        **_GEMINI_LIVE,
        "model_name": GEMINI_LIVE_1,
        "max_input_tokens": 131_072,
        "max_output_tokens": 65_536,
    },
    {
        **_GEMINI_LIVE,
        "model_name": GEMINI_LIVE_DUPLEX_1,
        "max_input_tokens": 64_000,
        "max_output_tokens": 64_000,
    },
    {
        "provider": "fishaudio",
        "model_name": REALTIME_1_MINI,
        # No stated output limit: the catalogue's defaults, which no reader
        # consults for a live model.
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
        "kind": "realtime",
        "reasoning_enum_values": None,
        "reasoning_doc_i18n_key": None,
        "is_active": True,
    },
)

#: Who vouches for each row: a person read the two Gemini rows' every capability
#: on the vendor's pages, while Realtime1-Mini's window is the catalogue's default.
PROVENANCE: dict[str, str] = {
    GEMINI_LIVE_1: "verified",
    GEMINI_LIVE_DUPLEX_1: "verified",
    REALTIME_1_MINI: "declared",
}

#: Each model's tariff -- the seed bundle's row, Gemini Live 1's audio pair and
#: image rate those of the bundle's two blocks.
TARIFFS: dict[str, Tariff] = {
    GEMINI_LIVE_1: Tariff(
        "0.75", "0.0375", "4.5", audio_input="3", audio_output="12", video_input="1"
    ),
    GEMINI_LIVE_DUPLEX_1: Tariff("0.09", None, "0", unit="per_audio_minute"),
    REALTIME_1_MINI: Tariff("1.2", None, "0", unit="per_audio_hour"),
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
    logger.info(
        "gemini-live-1, gemini-live-duplex-1 and realtime-1-mini: "
        "%d catalogue rows added, %d tariffs set",
        added,
        priced,
    )


def downgrade() -> None:
    """Retire the tariffs this migration dated; the catalogue rows stay.

    A catalogue row is not deleted: an administrator may have configured a slot
    on it since, and deactivating a referenced model is the trap ADR-244 names.
    """
    bind = op.get_bind()
    for name in TARIFFS:
        bind.execute(RETIRE_TARIFF, {"model_name": name, "effective_from": EFFECTIVE_FROM_AT})
