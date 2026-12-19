"""The Gemini Live 1 / Live Duplex 1 / Realtime1-Mini migration, the seed and the vendors agree.

The three models were read on their vendors' pages on 2026-12-17. Production
never replays the seed bundle, so ``7f3e2b9c5d14`` carries the rows and their
tariffs to the instances that upgrade; two copies of the same rows drift unless
something holds them equal.

``gemini-live-1`` matched no capability rule: without one it was a live model of
unknown shape (no camera, a blocking delegation), and without its audio pair the
live mode could not price it, so never offered it. ``gemini-live-duplex-1`` is
served by a wire LIA does not speak: its row must never lend it one. And the
model a Fish Audio agent runs in realtime mode is the one the seed prices, by the
same name. All of it is held here against what the vendors published.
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

from src.core.constants import FISHAUDIO_AGENT_REALTIME_MODEL
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.domains.live.pricing import rates_for, split_priced
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.providers.gemini_live_listing import is_conversational_live_model
from tests.fixtures.model_catalogue import declare_rows_vision
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT
    / "alembic"
    / "versions"
    / "2026_12_17_0300-7f3e2b9c5d14_seed_gemini_live_1_duplex_and_realtime_1_mini.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)
_SEED_AUDIO_BLOCK = re.compile(
    r"UPDATE llm_model_pricing p\s+SET audio_input_unit_price = (?P<input>[0-9.]+),\s+"
    r"audio_output_unit_price = (?P<output>[0-9.]+)\s+FROM llm_models m\s+"
    r"WHERE m\.id = p\.model_id AND p\.is_active AND m\.model_name IN \((?P<names>[^)]*)\);",
    re.S,
)
_SEED_VIDEO_BLOCK = re.compile(
    r"UPDATE llm_model_pricing p\s+SET video_input_unit_price = (?P<rate>[0-9.]+)\s+"
    r"FROM llm_models m\s+WHERE m\.id = p\.model_id AND p\.is_active AND m\.model_name IN "
    r"\((?P<names>[^)]*)\);",
    re.S,
)

LIVE_1 = "gemini-live-1"
DUPLEX = "gemini-live-duplex-1"
REALTIME = "realtime-1-mini"
#: The model Gemini Live 1 upgrades, whose list prices it « keeps ».
LIVE_4 = "gemini-4-live"

#: Read 2026-12-17: (input, cache read, output, unit). Google:
#: aistudio.google.com/docs/models/gemini-live-1, /gemini-live-duplex-1 and
#: /docs/pricing, the paid tier. Fish Audio: docs.fish.audio's pricing and
#: rate-limits page, « $1.20 / session hour ».
PUBLISHED_PRICES: dict[str, tuple[Decimal, Decimal | None, Decimal, str]] = {
    LIVE_1: (Decimal("0.75"), Decimal("0.0375"), Decimal("4.50"), "per_1m_tokens"),
    DUPLEX: (Decimal("0.09"), None, Decimal("0"), "per_audio_minute"),
    REALTIME: (Decimal("1.20"), None, Decimal("0"), "per_audio_hour"),
}
#: Gemini Live 1's audio pair and its image and video input rate (same page).
LIVE_1_AUDIO = (Decimal("3.00"), Decimal("12.00"))
LIVE_1_VIDEO = Decimal("1.00")
#: « Implicit caching only (95% discount; explicit caching is not supported) ».
CACHE_DISCOUNT = Decimal("0.95")

#: (input, output) limits the rows carry. Google states 131 072 / 65 536 for
#: Gemini Live 1 and « 64K » / « 64K » on the duplex's model card, read in
#: thousands; Fish Audio states no output limit: the catalogue's defaults.
LIMITS: dict[str, tuple[int, int]] = {
    LIVE_1: (131_072, 65_536),
    DUPLEX: (64_000, 64_000),
    REALTIME: (8_192, 4_096),
}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "seed_gemini_live_1_duplex_and_realtime_1_mini", _MIGRATION
    )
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


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8")


def _bundle_rows() -> list[re.Match[str]]:
    return list(_SEED_TARIFF.finditer(_seed_text()))


def _named(block: re.Match[str]) -> set[str]:
    return set(re.findall(r"'([^']+)'", block.group("names")))


def _published(tariff: Any) -> tuple[Decimal | None, Decimal | None, Decimal | None, str]:
    return (_decimal(tariff.input), _decimal(tariff.cached), _decimal(tariff.output), tariff.unit)


def test_the_migration_chains_after_the_audio_direct_keys_migration() -> None:
    module = _load()
    assert module.revision == "7f3e2b9c5d14"
    assert module.down_revision == "df366dd4c359"


def test_every_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert [row["model_name"] for row in module.CATALOGUE_ROWS] == [LIVE_1, DUPLEX, REALTIME]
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
        assert (
            _decimal(bundle.group("input")),
            _decimal(bundle.group("cached")),
            _decimal(bundle.group("output")),
            bundle.group("unit"),
        ) == _published(tariff), name


def test_the_rows_carry_what_the_vendors_published() -> None:
    module = _load()
    assert {name: _published(tariff) for name, tariff in module.TARIFFS.items()} == (
        PUBLISHED_PRICES
    )
    rows = {row["model_name"]: row for row in module.CATALOGUE_ROWS}
    assert {
        name: (row["max_input_tokens"], row["max_output_tokens"]) for name, row in rows.items()
    } == LIMITS
    for name in (LIVE_1, DUPLEX):
        gemini = rows[name]
        # Text or audio, image and video in; function calling; no structured outputs.
        assert gemini["provider"] == "gemini" and gemini["kind"] == "realtime", name
        assert gemini["supports_vision"] is True and gemini["supports_tools"] is True, name
        assert gemini["supports_structured_output"] is False, name
        assert gemini["reasoning_enum_values"] is None and gemini["is_active"] is True, name
    fish = rows[REALTIME]
    # Audio in and out, function tools, no image.
    assert fish["provider"] == "fishaudio" and fish["kind"] == "realtime"
    assert fish["supports_vision"] is False and fish["supports_tools"] is True
    assert module.PROVENANCE == {LIVE_1: "verified", DUPLEX: "verified", REALTIME: "declared"}


def test_gemini_live_1_bills_audio_and_images_as_the_seeds_blocks_say() -> None:
    """The bundle's temp table has no audio or image column: the rates live in the
    blocks at the end of the file, and the migration writes them in its own row."""
    live = _load().TARIFFS[LIVE_1]
    assert (_decimal(live.audio_input), _decimal(live.audio_output)) == LIVE_1_AUDIO
    assert _decimal(live.video_input) == LIVE_1_VIDEO
    audio = [b for b in _SEED_AUDIO_BLOCK.finditer(_seed_text()) if LIVE_1 in _named(b)]
    assert len(audio) == 1, "the bundle must pair Gemini Live 1's audio exactly once"
    assert (Decimal(audio[0]["input"]), Decimal(audio[0]["output"])) == LIVE_1_AUDIO
    video = [b for b in _SEED_VIDEO_BLOCK.finditer(_seed_text()) if LIVE_1 in _named(b)]
    assert len(video) == 1, "the bundle must price Gemini Live 1's images exactly once"
    assert Decimal(video[0]["rate"]) == LIVE_1_VIDEO


def test_the_time_billed_rows_declare_no_audio_pair() -> None:
    """A session-time tariff prices the session's audio whole: a token pair beside it would
    be read by nothing, or worse, by a meter that would add it to the clock. Their camera
    rate, per minute (hour) since ADR-299 amendment 2026-12-18, is d2e10cbe3dd4's."""
    module = _load()
    for name in (DUPLEX, REALTIME):
        tariff = module.TARIFFS[name]
        assert (tariff.audio_input, tariff.audio_output, tariff.video_input) == (None,) * 3, name
        for block in _SEED_AUDIO_BLOCK.finditer(_seed_text()):
            assert name not in _named(block), name
    camera = {
        name: Decimal(block["rate"])
        for block in _SEED_VIDEO_BLOCK.finditer(_seed_text())
        for name in _named(block)
    }
    # « $0.09 audio + $0.015 video » a minute; Realtime1-Mini takes audio alone.
    assert (camera[DUPLEX], camera[REALTIME]) == (Decimal("0.015"), Decimal("0"))


def test_gemini_live_1_keeps_the_list_prices_of_the_model_it_upgrades() -> None:
    """« It keeps the same paid-tier list prices and adds discounted billing for cached
    input »: Gemini 4 Live's row, plus a cache read at the stated 95 % discount."""
    [old] = [
        m for m in _bundle_rows() if m.group("model") == LIVE_4 and m.group("active") == "true"
    ]
    input_price, cached, output, _unit = PUBLISHED_PRICES[LIVE_1]
    assert (_decimal(old.group("input")), _decimal(old.group("output"))) == (input_price, output)
    assert _decimal(old.group("cached")) is None
    assert cached == input_price * (1 - CACHE_DISCOUNT)


#: The vendor's cache prices of the modalities no column carries (pricing page, read
#: 2026-12-17): « $0.15 (audio) », « $0.05 (image/video) ».
PUBLISHED_CACHE_AUDIO = Decimal("0.15")
PUBLISHED_CACHE_VIDEO = Decimal("0.05")


def test_the_cache_ratio_reproduces_every_cache_price_the_vendor_publishes() -> None:
    """The meter bills a cached token of any modality at the tariff's cache ratio
    (``live/pricing.cache_ratio``): that holds only because the vendor states ONE
    discount -- each of its three cache prices is the same share of its input."""
    live = _load().TARIFFS[LIVE_1]
    ratio = Decimal(live.cached) / Decimal(live.input)
    assert ratio == 1 - CACHE_DISCOUNT
    assert Decimal(live.audio_input) * ratio == PUBLISHED_CACHE_AUDIO
    assert Decimal(live.video_input) * ratio == PUBLISHED_CACHE_VIDEO


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff
    # The audio pair and the image rate travel IN the inserted row: an active
    # tariff an administrator set is never completed behind their back, and the
    # re-activation of a row a downgrade retired rewrites no price.
    assert "video_input_unit_price" in tariff and "audio_input_unit_price" in tariff
    assert "UPDATE llm_model_pricing" not in tariff
    reactivation = tariff.split("DO UPDATE", 1)[1]
    assert "price" not in reactivation


def test_the_bundle_vouches_for_the_verified_rows_only_where_it_inserted_them() -> None:
    module = _load()
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)'\s+"
        r"WHERE model_name IN \((?P<names>[^)]*)\)\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _seed_text().split("-- Read on their vendor's pages on 2026-12-17")[1],
    )
    assert block is not None, "the seed no longer vouches for the rows it inserts"
    assert block["provenance"] == "verified"
    verified = {name for name, provenance in module.PROVENANCE.items() if provenance == "verified"}
    assert set(re.findall(r"'([^']+)'", block["names"])) == verified


class TestGeminiLive1RunsItsFastDefaultMode:
    """aistudio.google.com/docs/live-api/thinking, /tools and the model page, 2026-12-17."""

    def test_the_key_listing_keeps_it_though_it_states_no_action(self) -> None:
        """Measured 2026-12-17: listed with no action at all, while its setup is
        accepted on ``BidiGenerateContent``; the duplex, listed the same way, is not."""
        assert is_conversational_live_model(LIVE_1, [])
        assert is_conversational_live_model(LIVE_1, ["bidiGenerateContent"])
        assert not is_conversational_live_model(DUPLEX, [])

    def test_it_is_offered_no_level_so_no_thinking_level_is_ever_sent(self) -> None:
        """A level switches it to the thinking lifecycle (NON_BLOCKING only, no
        scheduling, ``interactionStatus``), which this per-model row cannot state."""
        provider = GeminiLiveProvider()
        assert provider.thinking_levels_of(LIVE_1) == ()
        assert resolve_reasoning_profile("gemini_live", LIVE_1).levels == ()

    def test_its_capabilities_are_the_fast_default_modes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gemini 4 Live's row, but for the cancellation a NON_BLOCKING call never gets;
        the camera from the row this migration inserts (ADR-299 amendment 2026-12-18)."""
        declare_rows_vision(monkeypatch, _load().CATALOGUE_ROWS)
        provider = GeminiLiveProvider()
        caps = provider.capabilities_of(LIVE_1)
        assert caps.async_delegation is True
        assert caps.delivery_scheduling is True
        assert caps.reports_idle is False
        assert caps.cancels_on_interruption is False
        assert caps.thinking is False
        assert caps.video_input is True
        assert caps.direct_tools is True

    @pytest.fixture
    def tariff_from_the_seed(self) -> Iterator[None]:
        """The pricing cache as the bundle fills it for the two Gemini live models."""
        module = _load()
        live, duplex = module.TARIFFS[LIVE_1], module.TARIFFS[DUPLEX]
        prices = {
            LIVE_1: CachedModelPrice(
                input_unit_price=float(live.input),
                output_unit_price=float(live.output),
                cached_input_unit_price=float(live.cached),
                pricing_unit=live.unit,
                audio_input_unit_price=float(live.audio_input),
                audio_output_unit_price=float(live.audio_output),
                video_input_unit_price=float(live.video_input),
            ),
            DUPLEX: CachedModelPrice(
                input_unit_price=float(duplex.input),
                output_unit_price=float(duplex.output),
                cached_input_unit_price=float(duplex.input),
                pricing_unit=duplex.unit,
            ),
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
    def test_its_tariff_declares_it_for_the_live_mode(self) -> None:
        assert split_priced([LIVE_1]) == ([LIVE_1], [])
        rates = rates_for(LIVE_1)
        assert rates is not None
        assert rates.pricing_unit == "per_1m_tokens"
        assert (rates.audio_input_unit_price, rates.audio_output_unit_price) == (3.0, 12.0)
        assert rates.video_input_unit_price == 1.0

    @pytest.mark.usefixtures("tariff_from_the_seed")
    def test_the_duplex_is_priced_yet_never_lent_the_wire_it_is_not_served_on(self) -> None:
        """Its tariff prices its session time, but no rule of the ``BidiGenerateContent``
        wire describes it: should a listing ever name it, it gets the conservative row
        of an unknown model, and the activation probe judges the setup."""
        assert rates_for(DUPLEX) is not None
        provider = GeminiLiveProvider()
        assert provider.capabilities_of(DUPLEX) == provider.capabilities_of("gemini-99-unknown")


def test_the_model_a_realtime_agent_runs_is_the_one_the_seed_prices() -> None:
    """One name for the code and the seed; and an agent session is billed by its vendor,
    never by this tariff (``billing = "vendor"``, the record read at the end)."""
    assert FISHAUDIO_AGENT_REALTIME_MODEL == REALTIME
    assert FishAudioLiveProvider.billing == "vendor"
