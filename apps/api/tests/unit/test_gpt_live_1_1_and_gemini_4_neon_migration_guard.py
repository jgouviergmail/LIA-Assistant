"""The GPT-Live-1.1 / Gemini 4 Neon migration, the reference seed and the vendors' pages agree.

Both models were read on their vendors' pages on 2026-12-02. Production never
replays the seed bundle, so ``3cb8a9b75bd0`` carries the rows and their tariffs
to the instances that upgrade; two copies of the same rows drift unless
something holds them equal.

Neither name inherits from an older one. ``gpt-live-1.1`` is no dated form of
``gpt-live-1``, so without a tariff of its own the live mode names it unpriced
and never offers it; ``gemini-4-neon`` matched no reasoning rule, so a slot on
it was offered no ladder and sent no level. Both are held here against what the
vendors published.
"""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from src.core.config.llm import get_model_context_window
from src.core.llm_utils import resolve_priced_name
from src.core.reasoning_intent import Level, ReasoningIntent
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.domains.live.pricing import rates_for, split_priced
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.providers.openai_live_listing import is_conversational_live_model
from src.infrastructure.llm.reasoning.translate import translate
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT
    / "alembic"
    / "versions"
    / "2026_12_02_1600-3cb8a9b75bd0_seed_gpt_live_1_1_and_gemini_4_neon.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

GPT_LIVE = "gpt-live-1.1"
NEON = "gemini-4-neon"

#: Read 2026-12-02: (input, cache read, output) in USD per ``PUBLISHED_UNITS``.
#: OpenAI: developers.openai.com/api/docs/models/gpt-live-1.1 and the pricing
#: page -- 0.05 per ACTIVE minute of session. Google: the model page and
#: aistudio.google.com/docs/pricing, paid Standard tier (no free tier, nothing
#: introductory).
PUBLISHED_PRICES: dict[str, tuple[Decimal, Decimal | None, Decimal]] = {
    GPT_LIVE: (Decimal("0.05"), None, Decimal("0")),
    NEON: (Decimal("3"), Decimal("0.15"), Decimal("15")),
}
PUBLISHED_UNITS: dict[str, str] = {GPT_LIVE: "per_audio_minute", NEON: "per_1m_tokens"}

#: « The lower standby rate applies to WebRTC sessions while inference is
#: paused »: LIA's standby keeps no provider connection (ADR-329), so this rate
#: is never what a session of LIA pays -- held here so it cannot slip in.
GPT_LIVE_STANDBY_PER_MINUTE = Decimal("0.02")

#: « discounts cached input tokens by 95% on cache hits » (Neon's migration checklist).
NEON_CACHE_READ_RATIO = Decimal("0.05")

#: Neon's shared window and synchronous output, read on its model page.
NEON_LIMITS = (1_048_576, 65_536)

#: Low/medium/high: Neon also accepts ``xhigh``, which the pinned SDK refuses when
#: the client is built (the sentinel in ``test_gpt_6_2_and_gemini_4_migration_guard``
#: goes red the day it carries it).
NEON_LADDER = ("low", "medium", "high")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gpt_live_1_1_and_gemini_4_neon", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_seed_text(column: str, value: Any) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    if value is None:
        return "NULL"
    if column == "reasoning_enum_values":
        return f"{json.dumps(value)}'::jsonb"
    return str(value).lower()


def _decimal(text: str | None) -> Decimal | None:
    """A price as a number: ``NULL``/None is the absence of a price, never zero."""
    if text is None or text == "NULL":
        return None
    return Decimal(text)


def _tariff(match: re.Match[str]) -> tuple[Decimal | None, ...]:
    return tuple(_decimal(match.group(column)) for column in ("input", "cached", "output"))


def _migrated(tariff: Any) -> tuple[Decimal | None, ...]:
    return (_decimal(tariff.input), _decimal(tariff.cached), _decimal(tariff.output))


def _bundle_rows() -> list[re.Match[str]]:
    return list(_SEED_TARIFF.finditer(_SEED.read_text(encoding="utf-8")))


def test_the_migration_chains_after_the_news_fact_check_migration() -> None:
    module = _load()
    assert module.revision == "3cb8a9b75bd0"
    assert module.down_revision == "334305640562"


def test_every_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert [row["model_name"] for row in module.CATALOGUE_ROWS] == [GPT_LIVE, NEON]
    for row in module.CATALOGUE_ROWS:
        seed_row = seed_rows.get(row["model_name"])
        assert seed_row is not None, f"{row['model_name']} is migrated but not seeded"
        assert set(row) == set(seed_row), row["model_name"]
        mismatches = {
            column: (value, seed_row[column])
            for column, value in row.items()
            if _as_seed_text(column, value) != seed_row[column]
        }
        assert mismatches == {}, f"{row['model_name']}: {mismatches}"


def test_every_tariff_is_the_seed_bundles_only_row_for_its_model() -> None:
    """One row, active, dated like the migration: a fresh install, where the
    migration runs first, and the bundle's upsert land on the same row."""
    module = _load()
    assert set(module.TARIFFS) == {row["model_name"] for row in module.CATALOGUE_ROWS}
    for name, tariff in module.TARIFFS.items():
        [bundle] = [m for m in _bundle_rows() if m.group("model") == name]
        assert bundle.group("active") == "true", name
        assert bundle.group("effective") == module.EFFECTIVE_FROM, name
        assert bundle.group("unit") == tariff.unit, name
        assert _tariff(bundle) == _migrated(tariff), name


def test_the_rows_carry_what_the_vendors_published() -> None:
    module = _load()
    assert {name: _migrated(tariff) for name, tariff in module.TARIFFS.items()} == PUBLISHED_PRICES
    assert {name: tariff.unit for name, tariff in module.TARIFFS.items()} == PUBLISHED_UNITS
    rows = {row["model_name"]: row for row in module.CATALOGUE_ROWS}

    neon = rows[NEON]
    assert (neon["max_input_tokens"], neon["max_output_tokens"]) == NEON_LIMITS
    assert tuple(neon["reasoning_enum_values"]) == NEON_LADDER
    assert neon["kind"] == "chat" and neon["is_active"] is True
    assert neon["is_reasoning_model"] is True and neon["supports_vision"] is True
    assert neon["supports_tools"] is True and neon["supports_structured_output"] is True
    # Sampling is ignored in range and refused out of it.
    assert neon["supports_temperature"] is False and neon["supports_top_p"] is False

    live = rows[GPT_LIVE]
    # Audio and text, no image; function calling, no structured outputs.
    assert live["kind"] == "realtime" and live["is_active"] is True
    assert live["supports_vision"] is False and live["supports_tools"] is True
    assert live["supports_structured_output"] is False
    assert live["is_reasoning_model"] is False and live["reasoning_enum_values"] is None


def test_neons_cache_read_is_a_twentieth_of_its_input_price() -> None:
    input_price, cache_read, _output = PUBLISHED_PRICES[NEON]
    assert cache_read == input_price * NEON_CACHE_READ_RATIO


def test_gpt_live_1_1_is_billed_at_its_active_rate_never_its_standby_one() -> None:
    """In the migration AND in the bundle."""
    module = _load()
    [bundle] = [m for m in _bundle_rows() if m.group("model") == GPT_LIVE]
    assert _decimal(module.TARIFFS[GPT_LIVE].input) != GPT_LIVE_STANDBY_PER_MINUTE
    assert _decimal(bundle.group("input")) != GPT_LIVE_STANDBY_PER_MINUTE


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff


def test_the_bundle_vouches_for_neon_alone_and_only_where_it_inserted_it() -> None:
    """Both doors give a row they create the same provenance; GPT-Live-1.1 stays
    ``declared``: its vendor states no window."""
    module = _load()
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)'\s+"
        r"WHERE model_name = '(?P<name>[^']+)'\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _SEED.read_text(encoding="utf-8").split("-- Read on its vendor's pages on 2026-12-02")[1],
    )
    assert block is not None, "the seed no longer vouches for the row it inserts"
    assert (block["name"], block["provenance"]) == (NEON, module.PROVENANCE[NEON])
    assert module.PROVENANCE == {GPT_LIVE: "declared", NEON: "verified"}


class TestGemini4NeonThinksLikeHydrogen:
    """aistudio.google.com/docs/whats-new-gemini-4-neon, read 2026-12-02."""

    def test_its_ladder_is_the_one_its_family_translates(self) -> None:
        profile = resolve_reasoning_profile("gemini", NEON)
        assert profile.family == "gemini_level"
        assert profile.levels == NEON_LADDER
        assert profile.can_disable is False
        assert profile.default_enabled is True
        assert profile.supports_budget is False
        # « Neon defaults to high and supports xhigh, like Hydrogen ».
        assert profile.implicit_level == "high"

    @pytest.mark.parametrize(
        ("level", "expected"),
        [
            ("none", "low"),
            ("minimal", "low"),
            ("low", "low"),
            ("medium", "medium"),
            ("high", "high"),
            ("xhigh", "high"),
            ("max", "high"),
        ],
    )
    def test_it_sends_only_levels_the_sdk_carries(self, level: Level, expected: str) -> None:
        """``minimal`` is « rejected with an error », ``xhigh`` refused by the client."""
        profile = resolve_reasoning_profile("gemini", NEON)
        produced = translate(ReasoningIntent(level=level), profile, NEON, NEON_LIMITS[1])
        assert produced == {"thinking_level": expected, "include_thoughts": True}

    def test_the_static_window_table_says_what_the_vendor_says(self) -> None:
        """The fallback for a row that stays ``declared``."""
        assert get_model_context_window(NEON) == NEON_LIMITS[0]


class TestGptLive11IsOfferedOnceItHasATariff:
    """The live mode offers a model its key lists only when the tariff table
    declares it (ADR-300 wave 3)."""

    @pytest.fixture
    def tariffs_from_the_seed(self) -> Iterator[None]:
        """The pricing cache as the bundle fills it for the two GPT-Live models."""
        live = _load().TARIFFS[GPT_LIVE]
        minute = CachedModelPrice(
            input_unit_price=float(live.input),
            output_unit_price=float(live.output),
            cached_input_unit_price=0.0,
            pricing_unit=live.unit,
        )
        before = pricing_cache._local_cache
        pricing_cache._local_cache = PricingCacheData(
            models={"gpt-live-1": minute, GPT_LIVE: minute}, usd_eur_rate=0.9, last_refresh_ts=0.0
        )
        try:
            yield
        finally:
            pricing_cache._local_cache = before

    def test_the_key_listing_counts_it_as_a_conversation_model(self) -> None:
        assert is_conversational_live_model(GPT_LIVE)

    def test_it_inherits_no_tariff_from_gpt_live_1(self) -> None:
        """Not a dated form: without a row of its own it is unpriced, never offered."""
        assert resolve_priced_name(GPT_LIVE, {"gpt-live-1"}.__contains__) is None

    @pytest.mark.usefixtures("tariffs_from_the_seed")
    def test_its_tariff_declares_it_for_the_live_mode(self) -> None:
        assert split_priced(["gpt-live-1", GPT_LIVE]) == (["gpt-live-1", GPT_LIVE], [])
        rates = rates_for(GPT_LIVE)
        assert rates is not None
        assert rates.pricing_unit == "per_audio_minute"
        assert rates.input_unit_price == 0.05
        # A minute-billed model declares no audio pair.
        assert rates.audio_input_unit_price is None and rates.audio_output_unit_price is None

    def test_it_is_offered_no_thinking_ladder(self) -> None:
        assert resolve_reasoning_profile("openai_live", GPT_LIVE).levels == ()
