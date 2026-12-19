"""The GPT-Live-1.2 migration, the seed and the vendor agree.

The model was read on OpenAI's pages on 2026-12-18. Production never replays the
seed bundle, so ``def90e92e5b5`` carries the row and its tariff to the instances
that upgrade; two copies of the same row drift unless something holds them equal.

GPT-Live-1.2 is the first live model whose camera is billed by the MINUTE: the
image and video rate now means what its tariff's unit says (ADR-299 amendment
2026-12-18), and the column's comment, the provider's capability and the camera
policy are held here against what the vendor published.
"""

from __future__ import annotations

import importlib.util
import re
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from src.domains.live.pricing import rates_for, split_priced
from src.domains.live.providers.openai_live import OpenAiLiveProvider
from src.domains.live.video import video_input_for
from src.domains.llm.models import LLMModelPricing
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.providers.openai_live_listing import is_conversational_live_model
from tests.fixtures.model_catalogue import declare_rows_vision
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_VERSIONS = _API_ROOT / "alembic" / "versions"
_MIGRATION = _VERSIONS / "2026_12_18_2210-def90e92e5b5_seed_gpt_live_1_2.py"
_COLUMN_MIGRATION = _VERSIONS / "2026_12_04_1200-c63f9e1ad2b8_live_video_pricing.py"
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)
_SEED_VIDEO_BLOCK = re.compile(
    r"UPDATE llm_model_pricing p\s+SET video_input_unit_price = (?P<rate>[0-9.]+)\s+"
    r"FROM llm_models m\s+WHERE m\.id = p\.model_id AND p\.is_active AND m\.model_name IN "
    r"\((?P<names>[^)]*)\);",
    re.S,
)

LIVE_1_2 = "gpt-live-1.2"
LIVE_1_1 = "gpt-live-1.1"

#: Read 2026-12-18 on developers.openai.com/api/docs/pricing, « Live session duration »:
#: « Active | $0.05 | minute », « Active with video | $0.07 | minute » -- input, no cache
#: price, nothing billed as output, the unit.
PUBLISHED_PRICE = (Decimal("0.05"), None, Decimal("0"), "per_audio_minute")
#: « the $0.07 per minute video rate includes $0.05 for audio and $0.02 for video ».
PUBLISHED_VIDEO_MINUTE = Decimal("0.02")
PUBLISHED_ACTIVE_WITH_VIDEO = Decimal("0.07")
#: No output limit published: the catalogue's defaults, like GPT-Live-1.1's.
LIMITS = (8_192, 4_096)


def _load(path: Path = _MIGRATION) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_seed_text(value: Any) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    return "NULL" if value is None else str(value).lower()


def _decimal(text: str | None) -> Decimal | None:
    """A price as a number: ``NULL``/None is the absence of a price, never zero."""
    if text is None or text == "NULL":
        return None
    return Decimal(text)


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8")


def _named(block: re.Match[str]) -> set[str]:
    return set(re.findall(r"'([^']+)'", block.group("names")))


def test_the_migration_chains_after_the_jev_1_16_migration() -> None:
    module = _load()
    assert module.revision == "def90e92e5b5"
    assert module.down_revision == "511082d5b06a"


def test_the_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    [row] = module.CATALOGUE_ROWS
    seed_row = seed_rows.get(row["model_name"])
    assert seed_row is not None, "gpt-live-1.2 is migrated but not seeded"
    assert set(row) == set(seed_row)
    mismatches = {
        column: (value, seed_row[column])
        for column, value in row.items()
        if _as_seed_text(value) != seed_row[column]
    }
    assert mismatches == {}


def test_the_tariff_is_the_seed_bundles_only_row_for_the_model() -> None:
    """One row, active, dated like the migration: a fresh install, where the migration
    runs first, and the bundle's upsert land on the same row."""
    module = _load()
    tariff = module.TARIFFS[LIVE_1_2]
    [bundle] = [m for m in _SEED_TARIFF.finditer(_seed_text()) if m.group("model") == LIVE_1_2]
    assert bundle.group("active") == "true"
    assert bundle.group("effective") == module.EFFECTIVE_FROM
    assert (
        _decimal(bundle.group("input")),
        _decimal(bundle.group("cached")),
        _decimal(bundle.group("output")),
        bundle.group("unit"),
    ) == (_decimal(tariff.input), _decimal(tariff.cached), _decimal(tariff.output), tariff.unit)


def test_the_row_carries_what_the_vendor_published() -> None:
    module = _load()
    tariff = module.TARIFFS[LIVE_1_2]
    assert (
        _decimal(tariff.input),
        _decimal(tariff.cached),
        _decimal(tariff.output),
        tariff.unit,
    ) == PUBLISHED_PRICE
    assert _decimal(tariff.video_input) == PUBLISHED_VIDEO_MINUTE
    # The two published rows are one: the active minute plus the camera's minute.
    assert _decimal(tariff.input) + PUBLISHED_VIDEO_MINUTE == PUBLISHED_ACTIVE_WITH_VIDEO
    [row] = module.CATALOGUE_ROWS
    assert (row["max_input_tokens"], row["max_output_tokens"]) == LIMITS
    # Audio, text and video in; function calling; no structured outputs.
    assert row["provider"] == "openai" and row["kind"] == "realtime"
    assert row["supports_vision"] is True and row["supports_tools"] is True
    assert row["supports_structured_output"] is False
    assert row["reasoning_enum_values"] is None and row["is_active"] is True
    assert module.PROVENANCE == {LIVE_1_2: "declared"}


def test_the_bundle_prices_the_cameras_minute_once_as_the_migration_does() -> None:
    """The bundle's temp table has no image column: the rate lives in a block at the end
    of the file, and the migration writes it in its own row."""
    blocks = [b for b in _SEED_VIDEO_BLOCK.finditer(_seed_text()) if LIVE_1_2 in _named(b)]
    assert len(blocks) == 1, "the bundle must price GPT-Live-1.2's camera exactly once"
    assert Decimal(blocks[0]["rate"]) == PUBLISHED_VIDEO_MINUTE
    assert _named(blocks[0]) == {LIVE_1_2}


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff
    # The camera's rate travels IN the inserted row: an active tariff an
    # administrator set is never completed behind their back, and the
    # re-activation of a row a downgrade retired rewrites no price.
    assert "video_input_unit_price" in tariff
    assert "UPDATE llm_model_pricing" not in tariff
    reactivation = tariff.split("DO UPDATE", 1)[1]
    assert "price" not in reactivation


def test_the_column_says_its_new_meaning_and_its_downgrade_the_old_one() -> None:
    """The model's comment is the one the migration writes (``alembic check`` compares
    them), and the one it restores is the one the column was created with."""
    module = _load()
    column = LLMModelPricing.__table__.c.video_input_unit_price
    assert column.comment == module.VIDEO_COMMENT_AFTER
    assert _load(_COLUMN_MIGRATION)._VIDEO_INPUT_COMMENT == module.VIDEO_COMMENT_BEFORE
    assert "semantic = pricing_unit" in module.VIDEO_COMMENT_AFTER


class TestGptLive12InTheLiveMode:
    """developers.openai.com/api/docs/models/gpt-live-1.2 and the WebRTC guide, 2026-12-18."""

    def test_the_key_listing_keeps_it(self) -> None:
        assert is_conversational_live_model(LIVE_1_2)

    def test_it_sees_and_keeps_the_familys_wire(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The same native delegation and session row as 1.1, plus the camera its inserted
        row says it takes (ADR-299 amendment 2026-12-18); 1.1's row says it takes none."""
        declare_rows_vision(monkeypatch, _load().CATALOGUE_ROWS, blind=[LIVE_1_1])
        provider = OpenAiLiveProvider()
        caps, elder = provider.capabilities_of(LIVE_1_2), provider.capabilities_of(LIVE_1_1)
        assert caps.video_input is True and elder.video_input is False
        assert caps.direct_tools is False and caps.async_delegation is True
        assert caps.thinking is False and caps.resumes is False
        assert provider.thinking_levels_of(LIVE_1_2) == ()

    @pytest.fixture
    def tariff_from_the_seed(self) -> Iterator[None]:
        """The pricing cache as the bundle fills it for the two GPT-Live models."""
        tariff = _load().TARIFFS[LIVE_1_2]
        audio_only = CachedModelPrice(
            input_unit_price=float(tariff.input),
            output_unit_price=float(tariff.output),
            cached_input_unit_price=float(tariff.input),
            pricing_unit=tariff.unit,
        )
        prices = {
            LIVE_1_2: CachedModelPrice(
                input_unit_price=float(tariff.input),
                output_unit_price=float(tariff.output),
                cached_input_unit_price=float(tariff.input),
                pricing_unit=tariff.unit,
                video_input_unit_price=float(tariff.video_input),
            ),
            LIVE_1_1: audio_only,
        }
        before = pricing_cache._local_cache
        pricing_cache._local_cache = PricingCacheData(
            models=prices, usd_eur_rate=0.9, last_refresh_ts=0.0
        )
        try:
            yield
        finally:
            pricing_cache._local_cache = before

    @pytest.mark.usefixtures("tariff_from_the_seed")
    def test_its_tariff_declares_it_and_prices_its_camera_by_the_minute(self) -> None:
        assert split_priced([LIVE_1_2, LIVE_1_1]) == ([LIVE_1_2, LIVE_1_1], [])
        rates = rates_for(LIVE_1_2)
        assert rates is not None
        assert rates.pricing_unit == "per_audio_minute"
        assert rates.video_input_unit_price == float(PUBLISHED_VIDEO_MINUTE)

    @pytest.mark.usefixtures("tariff_from_the_seed")
    def test_its_session_offers_the_camera_and_1_1s_never_does(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declare_rows_vision(monkeypatch, _load().CATALOGUE_ROWS, blind=[LIVE_1_1])
        provider = OpenAiLiveProvider()
        seeing = video_input_for(provider.capabilities_of(LIVE_1_2), rates_for(LIVE_1_2))
        assert seeing is not None
        # Even under the same priced tariff, a model that does not see is offered none.
        assert video_input_for(provider.capabilities_of(LIVE_1_1), rates_for(LIVE_1_2)) is None
