"""The Nano Banana 2.1 migration, the reference seeds and Google's figures agree.

Production never replays the seed bundle, so ``f2b8d4e6a1c9`` carries the model to
upgraded instances: its catalogue row (the image slot names a catalogue model,
ADR-244), the TOKEN tariff the vendor bills beside each image (the prompt, a
reference image, the thinking) and its per-image prices. Two copies drift unless
something holds them equal.

The per-image prices are the image tokens at the published 30 USD per million:
1,120 tokens at 1K and 3,780 at 4K were MEASURED on 2026-11-18 (the vendor's size
table says 2,520 at 4K; its pricing page and the API say 3,780), 1,680 at 2K is
the table's and the pricing page's.
"""

from __future__ import annotations

import importlib.util
import json
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from src.domains.image_generation.families import (
    GEMINI_IMAGE_SIZES,
    GEMINI_NANO_BANANA,
    resolve_image_family,
)
from src.domains.image_generation.sizing import ImageSize
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT / "alembic" / "versions" / "2026_11_18_0300-f2b8d4e6a1c9_seed_gemini_nano_banana.py"
)
_SEEDS = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds"
_LLM_SEED = _SEEDS / "llm_pricing_seed.sql"
_IMAGE_SEED = _SEEDS / "image_generation_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)
_SEED_PRICE = re.compile(
    r"^\s*\(gen_random_uuid\(\), '(?P<provider>[a-z]+)'::llm_provider_enum, "
    r"'(?P<model>[^']+)', '(?P<quality>[^']+)', '(?P<size>[^']+)', "
    r"(?P<output>[0-9.]+), (?P<input>NULL|[0-9.]+), '(?P<effective>[^']+)', "
    r"(?P<active>true|false), NOW\(\), NOW\(\)\)",
    re.M,
)

MODEL = "gemini-nano-banana-2.1"
#: ai.google.dev/gemini-api/docs/pricing, read 2026-11-18, USD per million tokens.
PUBLISHED_IMAGE_TOKEN_PRICE = Decimal("30")
PUBLISHED_TOKEN_TARIFF = (Decimal("1.50"), None, Decimal("7.50"))
#: Image tokens per resolution: 1K and 4K measured 2026-11-18, 2K the vendor's.
IMAGE_TOKENS = {"1K": 1120, "2K": 1680, "4K": 3780}
#: The ratios offered: the three orientations a stored preference names.
OFFERED_RATIOS = ("1:1", "3:2", "2:3")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gemini_nano_banana", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _decimal(text: str | None) -> Decimal | None:
    if text is None or text == "NULL":
        return None
    return Decimal(text)


def _seed_prices() -> dict[str, re.Match[str]]:
    return {
        match.group("size"): match
        for match in _SEED_PRICE.finditer(_IMAGE_SEED.read_text(encoding="utf-8"))
        if match.group("model") == MODEL
    }


def _as_seed_text(column: str, value: Any) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    if value is None:
        return "NULL"
    if column == "reasoning_enum_values":
        return f"{json.dumps(value)}'::jsonb"
    return str(value).lower()


def test_the_migration_chains_after_the_gpt_6_2_and_gemini_4_migration() -> None:
    module = _load()
    assert module.revision == "f2b8d4e6a1c9"
    assert module.down_revision == "c4e19a7b2d60"


def test_the_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_row = {row["model_name"]: row for row in _catalogue_rows()}[MODEL]
    row = module.CATALOGUE_ROW
    assert set(row) == set(seed_row)
    mismatches = {
        column: (value, seed_row[column])
        for column, value in row.items()
        if _as_seed_text(column, value) != seed_row[column]
    }
    assert mismatches == {}
    assert (row["provider"], row["kind"], row["is_active"]) == ("gemini", "image", True)
    # Placeholders no reader consults for an image model: nobody curated them.
    assert module.PROVENANCE == "declared"


def test_the_token_tariff_is_the_bundle_s_only_row_and_the_vendor_s() -> None:
    module = _load()
    [bundle] = [
        match
        for match in _SEED_TARIFF.finditer(_LLM_SEED.read_text(encoding="utf-8"))
        if match.group("model") == MODEL
    ]
    seeded = tuple(_decimal(bundle.group(column)) for column in ("input", "cached", "output"))
    migrated = tuple(
        _decimal(value)
        for value in (
            module.TOKEN_TARIFF.input,
            module.TOKEN_TARIFF.cached,
            module.TOKEN_TARIFF.output,
        )
    )
    assert seeded == migrated == PUBLISHED_TOKEN_TARIFF
    assert (bundle.group("active"), bundle.group("unit")) == ("true", "per_1m_tokens")
    assert bundle.group("effective") == module.EFFECTIVE_FROM


def test_every_image_price_equals_its_seed_row() -> None:
    module = _load()
    seeded = _seed_prices()
    assert set(seeded) == set(module.IMAGE_PRICES)
    for size, price in module.IMAGE_PRICES.items():
        row = seeded[size]
        assert row.group("provider") == "gemini"
        assert row.group("quality") == module.QUALITY
        assert Decimal(row.group("output")) == Decimal(price), size
        assert row.group("input") == "NULL", size
        assert (row.group("effective"), row.group("active")) == (module.EFFECTIVE_FROM, "true")


def test_each_price_is_its_image_tokens_at_the_published_rate() -> None:
    module = _load()
    for size, price in module.IMAGE_PRICES.items():
        _ratio, resolution = GEMINI_IMAGE_SIZES[ImageSize.parse(size)]
        expected = IMAGE_TOKENS[resolution] * PUBLISHED_IMAGE_TOKEN_PRICE / 1_000_000
        assert Decimal(price) == expected, size


def test_the_offer_is_three_orientations_at_each_resolution_the_family_serves() -> None:
    module = _load()
    offered = {GEMINI_IMAGE_SIZES[ImageSize.parse(size)] for size in module.IMAGE_PRICES}
    assert offered == {
        (ratio, resolution) for ratio in OFFERED_RATIOS for resolution in IMAGE_TOKENS
    }
    assert resolve_image_family("gemini", MODEL) is GEMINI_NANO_BANANA
    for size in module.IMAGE_PRICES:
        assert (
            GEMINI_NANO_BANANA.pricing_refusal(module.QUALITY, size, has_input_price=False) is None
        )


def test_nothing_an_administrator_set_is_overridden() -> None:
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    for statement in (module.INSERT_TARIFF, module.INSERT_IMAGE_PRICE):
        text = str(statement)
        assert "NOT EXISTS" in text and ".is_active" in text
