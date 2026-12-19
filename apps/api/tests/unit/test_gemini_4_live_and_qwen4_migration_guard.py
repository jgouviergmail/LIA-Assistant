"""The Gemini 4 Live / Qwen4 migration, the reference seed and the vendors' pages agree.

The three models were read on their vendors' pages on 2026-12-04. Production
never replays the seed bundle, so ``d4f7a2c9e1b3`` carries the rows and their
tariffs to the instances that upgrade; two copies of the same rows drift unless
something holds them equal.

``gemini-4-live`` matched no capability rule: without one it was a live model of
unknown shape (no camera, a blocking delegation), and without its audio pair the
live mode could not price it, so never offered it. The two Qwen4 names match the
``qwen`` reasoning family by prefix, but a fresh install reads their window from
the static table, where they were absent (the 128K default against 1M). All of
it is held here against what the vendors published.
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
from src.core.constants import PROMPT_CACHE_WRITE_MULTIPLIER
from src.core.reasoning_intent import ReasoningIntent
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.domains.live.pricing import rates_for, split_priced
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.providers.gemini_live_listing import is_conversational_live_model
from src.infrastructure.llm.providers.qwen_chat import uses_explicit_cache
from src.infrastructure.llm.reasoning.translate import translate
from tests.fixtures.model_catalogue import declare_rows_vision
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT
    / "alembic"
    / "versions"
    / "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py"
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

LIVE = "gemini-4-live"
QWEN4_MAX = "qwen4-max"
QWEN4_35B = "qwen4-35b-a3b"
#: The model Gemini 4 Live replaces, whose token prices « stay the same ».
LIVE_38 = "gemini-3.8-live"

#: Read 2026-12-04: (input, cache read, output) in USD per 1M tokens. Google:
#: aistudio.google.com/docs/models/gemini-4-live and /docs/pricing, the paid tier.
#: Alibaba Cloud: the model pages and /model-pricing, Germany (Frankfurt), Global
#: scope, « Original prices » -- the implicit hit of qwen4-max is the one figure
#: its pages leave to the Model Studio console, read there the same day.
PUBLISHED_PRICES: dict[str, tuple[Decimal, Decimal | None, Decimal]] = {
    LIVE: (Decimal("0.75"), None, Decimal("4.50")),
    QWEN4_MAX: (Decimal("1.413"), Decimal("0.071"), Decimal("4.24")),
    QWEN4_35B: (Decimal("0.057"), Decimal("0.003"), Decimal("0.339")),
}
#: The console's other qwen4-max cache figures: an explicit read costs what an
#: implicit hit costs, an explicit write 125 % of the input (5 minutes) -- the
#: rate the ``qwen`` provider's write multiplier already bills, should LIA ever
#: mark this model explicitly.
QWEN4_MAX_EXPLICIT_READ = Decimal("0.071")
QWEN4_MAX_EXPLICIT_WRITE_5M = Decimal("1.767")
#: Gemini 4 Live's audio pair and its image and video input rate (same page).
LIVE_AUDIO = (Decimal("3.00"), Decimal("12.00"))
LIVE_VIDEO = Decimal("1.00")

#: (input, output) limits the rows carry. Google states 131 072 / 65 536;
#: qwen4-max states 991 808 / 131 072 without thinking; qwen4-35b-a3b states
#: « 991K » / « 128K », read in thousands so the row never claims more.
LIMITS: dict[str, tuple[int, int]] = {
    LIVE: (131_072, 65_536),
    QWEN4_MAX: (991_808, 131_072),
    QWEN4_35B: (991_000, 128_000),
}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gemini_4_live_and_qwen4", _MIGRATION)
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


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8")


def _bundle_rows() -> list[re.Match[str]]:
    return list(_SEED_TARIFF.finditer(_seed_text()))


def _named(block: re.Match[str]) -> set[str]:
    return set(re.findall(r"'([^']+)'", block.group("names")))


def test_the_migration_chains_after_the_orphan_work_liveness_migration() -> None:
    module = _load()
    assert module.revision == "d4f7a2c9e1b3"
    assert module.down_revision == "2185e268af17"


def test_every_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert [row["model_name"] for row in module.CATALOGUE_ROWS] == [LIVE, QWEN4_MAX, QWEN4_35B]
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
        assert bundle.group("unit") == tariff.unit == "per_1m_tokens", name
        assert _tariff(bundle) == _migrated(tariff), name


def test_the_rows_carry_what_the_vendors_published() -> None:
    module = _load()
    assert {name: _migrated(tariff) for name, tariff in module.TARIFFS.items()} == PUBLISHED_PRICES
    rows = {row["model_name"]: row for row in module.CATALOGUE_ROWS}
    assert {
        name: (row["max_input_tokens"], row["max_output_tokens"]) for name, row in rows.items()
    } == LIMITS

    live = rows[LIVE]
    # Text, image, audio and video in; function calling; no structured outputs.
    assert live["provider"] == "gemini" and live["kind"] == "realtime"
    assert live["supports_vision"] is True and live["supports_tools"] is True
    assert live["supports_structured_output"] is False
    assert live["reasoning_enum_values"] is None and live["is_active"] is True

    for name in (QWEN4_MAX, QWEN4_35B):
        qwen = rows[name]
        assert qwen["provider"] == "qwen" and qwen["kind"] == "chat", name
        assert qwen["supports_vision"] is True and qwen["supports_tools"] is True, name
        assert qwen["supports_structured_output"] is True, name
        assert qwen["is_reasoning_model"] is True, name
        # DashScope: presence_penalty, never frequency_penalty.
        assert qwen["supports_presence_penalty"] is True, name
        assert qwen["supports_frequency_penalty"] is False, name


def test_gemini_4_live_bills_audio_and_images_as_the_seeds_blocks_say() -> None:
    """The bundle's temp table has no audio or image column: the rates live in the
    blocks at the end of the file, and the migration writes them in its own row."""
    live = _load().TARIFFS[LIVE]
    assert (_decimal(live.audio_input), _decimal(live.audio_output)) == LIVE_AUDIO
    assert _decimal(live.video_input) == LIVE_VIDEO
    audio = [block for block in _SEED_AUDIO_BLOCK.finditer(_seed_text()) if LIVE in _named(block)]
    assert len(audio) == 1, "the bundle must pair Gemini 4 Live's audio exactly once"
    assert (Decimal(audio[0]["input"]), Decimal(audio[0]["output"])) == LIVE_AUDIO
    video = [block for block in _SEED_VIDEO_BLOCK.finditer(_seed_text()) if LIVE in _named(block)]
    assert len(video) == 1, "the bundle must price Gemini 4 Live's images exactly once"
    assert Decimal(video[0]["rate"]) == LIVE_VIDEO


def test_gemini_4_live_keeps_the_token_prices_of_the_model_it_replaces() -> None:
    """« Token pricing stays the same »: the bundle's 3.8 Live row says the same."""
    [old] = [
        m for m in _bundle_rows() if m.group("model") == LIVE_38 and m.group("active") == "true"
    ]
    assert _tariff(old) == PUBLISHED_PRICES[LIVE]


def test_each_cached_price_is_the_implicit_hit_the_vendor_states() -> None:
    """Both models have an implicit cache, so LIA marks nothing: a cached token is an
    implicit hit and no write is ever billed -- the rate each tariff declares."""
    module = _load()
    assert not uses_explicit_cache(QWEN4_MAX) and not uses_explicit_cache(QWEN4_35B)
    assert {name: _decimal(module.TARIFFS[name].cached) for name in (QWEN4_MAX, QWEN4_35B)} == {
        QWEN4_MAX: Decimal("0.071"),
        QWEN4_35B: Decimal("0.003"),
    }
    # The console prices an explicit read like an implicit hit, and an explicit
    # 5-minute write at « approximately 125 % » of the input (1.767 / 1.413): the
    # write multiplier the ``qwen`` provider bills is that rate within a tenth of a
    # percent.
    input_price, cached, _output = PUBLISHED_PRICES[QWEN4_MAX]
    assert cached == QWEN4_MAX_EXPLICIT_READ
    write_ratio = QWEN4_MAX_EXPLICIT_WRITE_5M / input_price
    assert abs(write_ratio - Decimal(str(PROMPT_CACHE_WRITE_MULTIPLIER))) < Decimal("0.001")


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


def test_the_bundle_vouches_for_the_three_only_where_it_inserted_them() -> None:
    module = _load()
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)'\s+"
        r"WHERE model_name IN \((?P<names>[^)]*)\)\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _seed_text().split("-- Read on their vendors' pages on 2026-12-04")[1],
    )
    assert block is not None, "the seed no longer vouches for the rows it inserts"
    assert block["provenance"] == "verified"
    assert set(re.findall(r"'([^']+)'", block["names"])) == set(module.PROVENANCE)
    assert set(module.PROVENANCE.values()) == {"verified"}


class TestGemini4LiveRunsItsFastDefaultMode:
    """aistudio.google.com/docs/live-api/thinking and the model comparison, 2026-12-04."""

    def test_the_key_listing_keeps_it_and_drops_its_translation_sibling(self) -> None:
        bidi = ["bidiGenerateContent"]
        assert is_conversational_live_model(LIVE, bidi)
        assert not is_conversational_live_model("gemini-4-live-translate", bidi)

    def test_it_is_offered_no_level_so_no_thinking_level_is_ever_sent(self) -> None:
        """A level switches it to Extended Thinking's lifecycle, which this
        per-model capability row cannot state."""
        provider = GeminiLiveProvider()
        assert provider.thinking_levels_of(LIVE) == ()
        assert resolve_reasoning_profile("gemini_live", LIVE).levels == ()

    def test_its_capabilities_are_the_fast_default_modes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both call behaviours and result scheduling, ``turnComplete`` closing the
        turn, images read one a second at most -- 3.8 Live's lifecycle. The camera is
        the inserted row's; 3.8 Live's row sees since migration d8f3d6a7cb97."""
        declare_rows_vision(monkeypatch, _load().CATALOGUE_ROWS, seeing=[LIVE_38])
        provider = GeminiLiveProvider()
        caps = provider.capabilities_of(LIVE)
        assert caps.async_delegation is True
        assert caps.delivery_scheduling is True
        assert caps.reports_idle is False
        assert caps.thinking is False
        assert caps.video_input is True
        assert caps.direct_tools is True
        assert caps == provider.capabilities_of(LIVE_38)

    @pytest.fixture
    def tariff_from_the_seed(self) -> Iterator[None]:
        """The pricing cache as the bundle fills it for Gemini 4 Live."""
        live = _load().TARIFFS[LIVE]
        price = CachedModelPrice(
            input_unit_price=float(live.input),
            output_unit_price=float(live.output),
            cached_input_unit_price=float(live.input),
            pricing_unit=live.unit,
            audio_input_unit_price=float(live.audio_input),
            audio_output_unit_price=float(live.audio_output),
            video_input_unit_price=float(live.video_input),
        )
        before = pricing_cache._local_cache
        pricing_cache._local_cache = PricingCacheData(
            models={LIVE: price}, usd_eur_rate=0.9, last_refresh_ts=0.0
        )
        try:
            yield
        finally:
            pricing_cache._local_cache = before

    @pytest.mark.usefixtures("tariff_from_the_seed")
    def test_its_tariff_declares_it_for_the_live_mode(self) -> None:
        assert split_priced([LIVE]) == ([LIVE], [])
        rates = rates_for(LIVE)
        assert rates is not None
        assert rates.pricing_unit == "per_1m_tokens"
        assert (rates.audio_input_unit_price, rates.audio_output_unit_price) == (3.0, 12.0)


class TestQwen4ThinksThroughTheQwenFamily:
    """The deep-thinking guide, 2026-12-04: hybrid thinking, ``enable_thinking``
    and ``thinking_budget`` accepted (qwen4-max's own defaults page)."""

    @pytest.mark.parametrize("name", [QWEN4_MAX, QWEN4_35B])
    def test_its_family_is_the_toggle_and_budget_one(self, name: str) -> None:
        profile = resolve_reasoning_profile("qwen", name)
        assert profile.family == "qwen_toggle_budget"
        assert profile.can_disable is True
        assert "none" in profile.levels

    @pytest.mark.parametrize("name", [QWEN4_MAX, QWEN4_35B])
    def test_none_switches_thinking_off_and_a_level_on(self, name: str) -> None:
        profile = resolve_reasoning_profile("qwen", name)
        off = translate(ReasoningIntent(level="none"), profile, name, LIMITS[name][1])
        on = translate(ReasoningIntent(level="high"), profile, name, LIMITS[name][1])
        assert off == {"extra_body": {"enable_thinking": False}}
        assert on == {"extra_body": {"enable_thinking": True}}

    @pytest.mark.parametrize("name", [QWEN4_MAX, QWEN4_35B])
    def test_the_static_window_table_says_what_the_vendor_says(self, name: str) -> None:
        """The fallback for a row that stays ``declared`` -- a 1 000 000-token context."""
        assert get_model_context_window(name) == 1_000_000


@pytest.mark.parametrize("name", ["qwen3.8-max", "qwen3.7-plus"])
def test_the_older_1m_qwen_rows_the_bundle_seeds_have_their_window_too(name: str) -> None:
    """Seeded with no migration, these rows stay ``declared`` on a fresh install,
    where the window is read from the static table: they fell to the 128K default."""
    seed = {row["model_name"]: row for row in _catalogue_rows()}
    assert seed[name]["max_input_tokens"] == "991808"
    assert get_model_context_window(name) == 1_000_000
