"""Carry Gemini Nano Banana 2.1, the Gemini image model, to upgraded instances.

Revision ID: f2b8d4e6a1c9
Revises: c4e19a7b2d60
Create Date: 2026-11-18 03:00:00.000000

Read on 2026-11-18 on Google's pages (the model page, the image-generation guide,
the pricing page) and MEASURED the same day on the Interactions API (ADR-305).
Google bills an image call in two parts, and both travel here:

* the catalogue row the image slot names (ADR-244), kind ``image``: its token
  limits and sampling flags are the placeholders no reader consults for an image
  model -- the family (``image_generation/families.py``) declares what it accepts
  -- so its provenance stays ``declared``;
* the TOKEN tariff billed beside every image (``llm_model_pricing``): input, text
  and images, 1.50 USD per million; output text and thinking, 7.50 -- measured at
  16 to 30 % on top of a 1K image over three calls;
* the per-image prices (``image_generation_pricing``): the image tokens at 30 USD
  per million -- 1,120 tokens at 1K and 3,780 at 4K measured, 1,680 at 2K -- for
  the three orientations at each resolution, no reference-image price (billed as
  input tokens).

An upgraded instance never replays the seed bundle (``APPLY_SEEDS=false`` in
production), so the rows travel here, under this repository's rules: the catalogue
row is inserted only when the model is unknown, a tariff or a price only where none
is active -- an administrator's stand. A guard test holds the bundle and these
values equal.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2b8d4e6a1c9"
down_revision: str | None = "c4e19a7b2d60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: The day the vendor's pages were read, and the seed bundles' rows' date.
EFFECTIVE_FROM = "2026-11-18T00:00:00+00:00"
#: The same instant as a bound value: asyncpg refuses a string for a
#: ``timestamptz`` parameter where psycopg casts it.
EFFECTIVE_FROM_AT = datetime.fromisoformat(EFFECTIVE_FROM)
PRICING_UNIT = "per_1m_tokens"
#: Nobody curated the placeholders below: see the module docstring.
PROVENANCE = "declared"
MODEL = "gemini-nano-banana-2.1"
PROVIDER = "gemini"
#: The family's one quality: the vendor has no such setting.
QUALITY = "standard"


class Tariff(NamedTuple):
    """One token tariff, USD per million tokens (``cached`` None: no cache price)."""

    input: str
    cached: str | None
    output: str


#: Column names the seed's, values the seed's row -- the shape of the Qwen image rows.
CATALOGUE_ROW: dict[str, Any] = {
    "provider": PROVIDER,
    "model_name": MODEL,
    "max_input_tokens": 8192,
    "max_output_tokens": 4096,
    "supports_tools": False,
    "supports_structured_output": False,
    "supports_strict_mode": False,
    "supports_streaming": False,
    "supports_vision": True,
    "is_reasoning_model": False,
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "kind": "image",
    "reasoning_enum_values": None,
    "reasoning_doc_i18n_key": None,
    "is_active": True,
}

#: The token part of the bill; no context caching on this model, so no cached price.
TOKEN_TARIFF = Tariff("1.50", None, "7.50")

#: USD per image, by output size: the three orientations at 1K, 2K and 4K.
IMAGE_PRICES: dict[str, str] = {
    "1024x1024": "0.0336",
    "1264x848": "0.0336",
    "848x1264": "0.0336",
    "2048x2048": "0.0504",
    "2528x1696": "0.0504",
    "1696x2528": "0.0504",
    "4096x4096": "0.1134",
    "5056x3392": "0.1134",
    "3392x5056": "0.1134",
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

#: The token tariff, only where the model has none active; a row a downgrade
#: retired comes back rather than a second one being inserted.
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

#: One per-image price, only where its (model, quality, size) has none active. Each
#: parameter is bound ONCE, typed, in a VALUES row: under asyncpg a name bound in
#: the select list and again in a comparison becomes two types (ADR-305).
INSERT_IMAGE_PRICE = sa.text("""
    INSERT INTO image_generation_pricing (
        id, provider, model, quality, size, cost_per_image_usd,
        cost_per_input_image_usd, effective_from, is_active, created_at, updated_at
    )
    SELECT gen_random_uuid(), CAST(v.provider AS llm_provider_enum), v.model, v.quality,
           v.size, v.output_price, NULL, v.effective_from, true, NOW(), NOW()
      FROM (VALUES (
           CAST(:provider AS varchar), CAST(:model AS varchar),
           CAST(:quality AS varchar), CAST(:size AS varchar),
           CAST(:output_price AS numeric), CAST(:effective_from AS timestamptz)
      )) AS v(provider, model, quality, size, output_price, effective_from)
     WHERE NOT EXISTS (
           SELECT 1 FROM image_generation_pricing p
            WHERE p.model = v.model AND p.quality = v.quality AND p.size = v.size
              AND p.is_active
     )
    ON CONFLICT (model, quality, size, effective_from) DO UPDATE
       SET is_active = true, updated_at = NOW()
    """)

#: Downgrade: retire what this migration dated.
RETIRE_TARIFF = sa.text("""
    UPDATE llm_model_pricing p
       SET is_active = false, updated_at = NOW()
      FROM llm_models m
     WHERE m.id = p.model_id
       AND m.model_name = :model_name
       AND p.effective_from = :effective_from
       AND p.is_active
    """)
RETIRE_IMAGE_PRICES = sa.text("""
    UPDATE image_generation_pricing
       SET is_active = false, updated_at = NOW()
     WHERE model = :model AND effective_from = :effective_from AND is_active
    """)


def model_params() -> dict[str, Any]:
    """The bind parameters of the catalogue row."""
    return {**CATALOGUE_ROW, "capability_provenance": PROVENANCE}


def tariff_params() -> dict[str, Any]:
    """The bind parameters of the token tariff."""
    return {
        "model_name": MODEL,
        "input_price": TOKEN_TARIFF.input,
        "cached_price": TOKEN_TARIFF.cached,
        "output_price": TOKEN_TARIFF.output,
        "unit": PRICING_UNIT,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def image_price_params(size: str, price: str) -> dict[str, Any]:
    """The bind parameters of one per-image price.

    Args:
        size: The output size.
        price: Its USD price per image.

    Returns:
        The parameters :data:`INSERT_IMAGE_PRICE` takes.
    """
    return {
        "provider": PROVIDER,
        "model": MODEL,
        "quality": QUALITY,
        "size": size,
        "output_price": price,
        "effective_from": EFFECTIVE_FROM_AT,
    }


def upgrade() -> None:
    """Add the model where unknown, its token tariff and its images' prices where none is active."""
    bind = op.get_bind()
    added = bind.execute(INSERT_MODEL, model_params()).rowcount
    priced = bind.execute(INSERT_TARIFF, tariff_params()).rowcount
    images = sum(
        bind.execute(INSERT_IMAGE_PRICE, image_price_params(size, price)).rowcount
        for size, price in IMAGE_PRICES.items()
    )
    logger.info(
        "gemini nano banana: %d catalogue row, %d token tariff, %d image prices added",
        added,
        priced,
        images,
    )


def downgrade() -> None:
    """Retire the prices this migration dated; the catalogue row stays.

    A slot may name the model: removing its row would orphan the slot (ADR-244).
    """
    bind = op.get_bind()
    bind.execute(RETIRE_TARIFF, {"model_name": MODEL, "effective_from": EFFECTIVE_FROM_AT})
    bind.execute(RETIRE_IMAGE_PRICES, {"model": MODEL, "effective_from": EFFECTIVE_FROM_AT})
