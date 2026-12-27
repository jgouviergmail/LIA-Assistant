"""The Claude 5.6 migration, the reference seed and Anthropic's pages agree.

Claude Opus 5.6 and Claude Sonnet 5.6 were read on their vendor's pages on 2026-12-21.
Production never replays the seed bundle, so ``35eb3a80c073`` carries the two rows and
their tariffs to the instances that upgrade; two copies of the same rows drift unless
something holds them equal.

Each name starts with the name of the generation before it, and every rule table of
ADR-306 matches by prefix: what the rows state is held here against the surface and the
ladder the code gives them (the surface itself is held in ``test_claude_surface.py``).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from src.core.claude_surface import claude_surface
from src.core.config.llm import get_model_context_window
from src.core.constants import (
    PROMPT_CACHE_EXTENDED_WRITE_MULTIPLIER,
    PROMPT_CACHE_WRITE_MULTIPLIER,
)
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.infrastructure.llm.tool_deferral import deferral_mechanism
from tests.helpers.alembic_migrations import load_migration
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

MIGRATION = load_migration("2026_12_21_2340-35eb3a80c073_seed_claude_opus_5_6_and_sonnet_5_6.py")

_SEED = (
    Path(__file__).resolve().parents[4]
    / "infrastructure"
    / "database"
    / "seeds"
    / "llm_pricing_seed.sql"
)
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

#: platform.claude.com/docs/en/about-claude/pricing, read 2026-12-21, USD per million
#: tokens: (input, cache read, output), then the 5-minute and the 1-hour cache writes.
PUBLISHED_PRICES: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    "claude-opus-5-6": (Decimal("4"), Decimal("0.20"), Decimal("20")),
    "claude-sonnet-5-6": (Decimal("2"), Decimal("0.10"), Decimal("10")),
}
PUBLISHED_CACHE_WRITES: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-6": (Decimal("5"), Decimal("8")),
    "claude-sonnet-5-6": (Decimal("2.50"), Decimal("4")),
}

#: The models overview: context window and max output, the same for both.
PUBLISHED_LIMITS = (1_000_000, 128_000)

#: The effort reference; no off switch, thinking is always on.
PUBLISHED_LADDER = ("low", "medium", "high", "xhigh", "max")
PUBLISHED_DEFAULT_EFFORT = "medium"


def _as_seed_text(column: str, value: Any) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    if column == "reasoning_enum_values":
        return f"{json.dumps(value)}'::jsonb"
    return str(value).lower()


def _bundle_tariffs(model: str) -> list[re.Match[str]]:
    text = _SEED.read_text(encoding="utf-8")
    return [row for row in _SEED_TARIFF.finditer(text) if row["model"] == model]


def _prices(tariff: Any) -> tuple[Decimal, Decimal, Decimal]:
    return Decimal(tariff.input), Decimal(tariff.cached), Decimal(tariff.output)


def test_it_chains_after_the_rag_corpus_revisions_migration() -> None:
    assert MIGRATION.revision == "35eb3a80c073"
    assert MIGRATION.down_revision == "22910f87dbba"


def test_every_migrated_catalogue_row_equals_its_seed_row() -> None:
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert {row["model_name"] for row in MIGRATION.CATALOGUE_ROWS} == set(PUBLISHED_PRICES)

    for row in MIGRATION.CATALOGUE_ROWS:
        seed_row = seed_rows[row["model_name"]]
        assert set(row) == set(seed_row), row["model_name"]
        spelled = {column: _as_seed_text(column, value) for column, value in row.items()}
        assert spelled == seed_row, row["model_name"]


@pytest.mark.parametrize("model", sorted(PUBLISHED_PRICES))
def test_its_tariff_is_the_bundles_only_row_at_the_published_price(model: str) -> None:
    """One row, active, dated like the migration: a fresh install, where the migration
    runs first, and the bundle's upsert land on the same row."""
    [bundle] = _bundle_tariffs(model)

    assert bundle["active"] == "true"
    assert bundle["effective"] == MIGRATION.EFFECTIVE_FROM
    assert bundle["unit"] == MIGRATION.PRICING_UNIT
    in_bundle = (Decimal(bundle["input"]), Decimal(bundle["cached"]), Decimal(bundle["output"]))
    assert in_bundle == _prices(MIGRATION.TARIFFS[model]) == PUBLISHED_PRICES[model]


@pytest.mark.parametrize("model", sorted(PUBLISHED_PRICES))
def test_its_cache_writes_are_priced_by_the_provider_multipliers(model: str) -> None:
    """1.25x the input for five minutes and 2x for an hour: applied by the cost
    computation to every Anthropic tariff, never a stored price."""
    input_price = PUBLISHED_PRICES[model][0]

    assert (
        input_price * Decimal(str(PROMPT_CACHE_WRITE_MULTIPLIER)),
        input_price * Decimal(str(PROMPT_CACHE_EXTENDED_WRITE_MULTIPLIER)),
    ) == PUBLISHED_CACHE_WRITES[model]


def test_the_rows_state_what_the_vendor_published() -> None:
    for row in MIGRATION.CATALOGUE_ROWS:
        name = row["model_name"]
        assert (row["max_input_tokens"], row["max_output_tokens"]) == PUBLISHED_LIMITS, name
        assert tuple(row["reasoning_enum_values"]) == PUBLISHED_LADDER, name
        assert row["supports_vision"] is True, name


def test_the_rows_say_what_the_code_does_with_these_models() -> None:
    """A row that disagrees with the prefix tables offers a level the request never
    carries, or a sampling field the API answers with a 400."""
    for row in MIGRATION.CATALOGUE_ROWS:
        name = row["model_name"]
        profile = resolve_reasoning_profile(row["provider"], name)
        assert tuple(row["reasoning_enum_values"]) == profile.levels, name
        assert profile.can_disable is False, name
        assert profile.implicit_level == PUBLISHED_DEFAULT_EFFORT, name
        assert row["supports_temperature"] is claude_surface(name).accepts_sampling, name
        assert row["supports_top_p"] is False, name
        # The fallback for a row nobody vouched for.
        assert get_model_context_window(name) == PUBLISHED_LIMITS[0], name


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    assert "ON CONFLICT (model_name) DO NOTHING" in str(MIGRATION.INSERT_MODEL)
    tariff = str(MIGRATION.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff


def test_the_bundle_vouches_and_defers_only_where_it_inserted_the_rows() -> None:
    """Both doors give a row they create the same provenance and the same tool capacity;
    a row that stood before the bundle ran keeps its own."""
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)',\s+"
        r"supports_deferred_tools = (?P<deferred>true|false)\s+"
        r"WHERE model_name IN \('claude-opus-5-6', 'claude-sonnet-5-6'\)\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _SEED.read_text(encoding="utf-8"),
    )
    assert block is not None, "the seed no longer vouches for the rows it inserts"
    assert block["provenance"] == MIGRATION.PROVENANCE
    assert (block["deferred"] == "true") is MIGRATION.SUPPORTS_DEFERRED_TOOLS

    for row in MIGRATION.CATALOGUE_ROWS:
        params = MIGRATION.model_params(row)
        assert params["capability_provenance"] == MIGRATION.PROVENANCE
        assert params["supports_deferred_tools"] is MIGRATION.SUPPORTS_DEFERRED_TOOLS
        # A flag LIA has no mechanism for would be inert.
        assert deferral_mechanism(row["provider"]) is not None
