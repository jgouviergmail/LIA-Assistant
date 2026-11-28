"""The GPT-6.2 / Gemini 4 migration, the reference seed and the vendors' pages agree.

GPT-6.2 Astra and Sol joined the OpenAI API on 2026-11-17, Gemini 4 Carbon and
Hydrogen the Gemini API on 2026-11-10 and 2026-11-12. Production never replays
the seed bundle, so ``c4e19a7b2d60`` carries the rows and their tariffs to the
instances that upgrade; two copies of the same rows drift unless something
holds them equal.

Each name starts with an older one, and every rule table matches by prefix:
``gpt-6.2-sol`` would take the ``gpt-6`` ladder and its ``none``, which OpenAI
refuses with a 400, and the two Gemini names matched no rule at all, so the
coverage guard read them as reasoning models with no family. Their ladders,
windows and cache families are held here against what the vendors published.
"""

from __future__ import annotations

import importlib.util
import json
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any, get_args

import pytest

from src.core.config.llm import get_model_context_window
from src.core.constants import PROMPT_CACHE_WRITE_MULTIPLIER
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.infrastructure.llm.model_capabilities_cache import is_reasoning_model
from src.infrastructure.llm.providers.openai_payload import supports_cache_breakpoints
from src.infrastructure.llm.providers.responses_adapter import is_responses_api_eligible
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT / "alembic" / "versions" / "2026_11_18_0200-c4e19a7b2d60_seed_gpt_6_2_and_gemini_4.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

ASTRA = "gpt-6.2-astra"
SOL = "gpt-6.2-sol"
CARBON = "gemini-4-carbon"
HYDROGEN = "gemini-4-hydrogen"
GPT_6_2 = (ASTRA, SOL)
GEMINI_4 = (CARBON, HYDROGEN)

#: Read 2026-11-18, USD per million tokens: (input, cache read, output).
#: OpenAI: developers.openai.com/api/docs/pricing, Standard tier, short context
#: (nothing there is introductory for these two). Google:
#: ai.google.dev/gemini-api/docs/pricing, paid Standard tier -- Carbon at the
#: rate « starting December 1, 2026 », not its introductory 2 / 0.10 / 10.
PUBLISHED_PRICES: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    ASTRA: (Decimal("8"), Decimal("0.40"), Decimal("40")),
    SOL: (Decimal("2"), Decimal("0.10"), Decimal("10")),
    CARBON: (Decimal("4"), Decimal("0.20"), Decimal("20")),
    HYDROGEN: (Decimal("1.50"), Decimal("0.075"), Decimal("7.50")),
}

#: The introductory Carbon rate the owner's rule leaves out (« through
#: November 30, 2026 »): held here so a later edit cannot slip it back in.
CARBON_INTRODUCTORY = (Decimal("2"), Decimal("0.10"), Decimal("10"))

#: The cache writes the pricing page lists for the default 30-minute lifetime.
GPT_6_2_CACHE_WRITE: dict[str, Decimal] = {ASTRA: Decimal("10"), SOL: Decimal("2.50")}

#: « 0.05x on GPT-6.2 Astra, GPT-6.2 Sol » (the prompt-caching guide); Gemini 4's
#: implicit cache bills the same twentieth (0.20 of 4, 0.075 of 1.50).
CACHE_READ_RATIO = Decimal("0.05")

#: (input, output) tokens: OpenAI's maximum input and output tokens; Google's
#: shared 1 048 576-token window and synchronous output.
PUBLISHED_LIMITS: dict[str, tuple[int, int]] = {
    ASTRA: (922_000, 128_000),
    SOL: (922_000, 128_000),
    CARBON: (1_048_576, 65_536),
    HYDROGEN: (1_048_576, 65_536),
}

#: The ladder each row offers: no ``none`` on GPT-6.2 (a 400), and on Gemini 4
#: low/medium/high -- Hydrogen's ``xhigh`` is left out because the pinned SDK
#: refuses it when the client is built.
PUBLISHED_LADDERS: dict[str, tuple[str, ...]] = {
    ASTRA: ("low", "medium", "high", "xhigh", "max"),
    SOL: ("low", "medium", "high", "xhigh", "max"),
    CARBON: ("low", "medium", "high"),
    HYDROGEN: ("low", "medium", "high"),
}

#: The depth each Gemini 4 model applies when the request names none.
UNASKED_DEPTH: dict[str, str] = {CARBON: "medium", HYDROGEN: "high"}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gpt_6_2_and_gemini_4", _MIGRATION)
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


def test_the_migration_chains_after_the_training_mail_formatting_migration() -> None:
    module = _load()
    assert module.revision == "c4e19a7b2d60"
    assert module.down_revision == "b3e7619a0f52"


def test_every_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert [row["model_name"] for row in module.CATALOGUE_ROWS] == [*GPT_6_2, *GEMINI_4]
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
        assert bundle.group("unit") == module.PRICING_UNIT, name
        assert _tariff(bundle) == _migrated(tariff), name


def test_the_rows_carry_what_the_vendors_published() -> None:
    module = _load()
    assert {name: _migrated(tariff) for name, tariff in module.TARIFFS.items()} == PUBLISHED_PRICES
    rows = {row["model_name"]: row for row in module.CATALOGUE_ROWS}
    assert set(rows) == set(PUBLISHED_LIMITS) == set(PUBLISHED_LADDERS)
    for name, (max_in, max_out) in PUBLISHED_LIMITS.items():
        row = rows[name]
        assert (row["max_input_tokens"], row["max_output_tokens"]) == (max_in, max_out), name
        assert tuple(row["reasoning_enum_values"]) == PUBLISHED_LADDERS[name], name
        assert row["supports_vision"] is True and row["is_reasoning_model"] is True, name
        # Sampling is refused or ignored on every one of them.
        assert row["supports_temperature"] is False and row["supports_top_p"] is False, name
        assert row["is_active"] is True and row["kind"] == "chat", name


def test_carbon_is_billed_at_its_regular_rate_not_its_introductory_one() -> None:
    """The owner's rule: the nominal price, never a promotion that ends -- in
    the migration AND in the bundle."""
    module = _load()
    [bundle] = [m for m in _bundle_rows() if m.group("model") == CARBON]
    assert _migrated(module.TARIFFS[CARBON]) != CARBON_INTRODUCTORY
    assert _tariff(bundle) != CARBON_INTRODUCTORY


@pytest.mark.parametrize("name", sorted(PUBLISHED_PRICES))
def test_the_cache_read_is_a_twentieth_of_the_input_price(name: str) -> None:
    input_price, cache_read, _output = PUBLISHED_PRICES[name]
    assert cache_read == input_price * CACHE_READ_RATIO


@pytest.mark.parametrize("name", GPT_6_2)
def test_gpt_6_2_cache_writes_are_priced_by_the_provider_multiplier(name: str) -> None:
    """The 30-minute write the pricing page lists is 1.25x the input: the
    multiplier the cost computation applies to every OpenAI tariff -- never a
    stored price."""
    input_price = PUBLISHED_PRICES[name][0]
    assert input_price * Decimal(str(PROMPT_CACHE_WRITE_MULTIPLIER)) == GPT_6_2_CACHE_WRITE[name]


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff


def test_the_bundle_vouches_for_the_rows_only_where_it_inserted_them() -> None:
    """Both doors give a row they create the same provenance; a row that stood
    before the bundle ran keeps whatever provenance it had."""
    module = _load()
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)'\s+"
        r"WHERE model_name IN \((?P<names>[^)]*)\)\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _SEED.read_text(encoding="utf-8").split("-- Read on their vendors' pages on 2026-11-18")[1],
    )
    assert block is not None, "the seed no longer vouches for the rows it inserts"
    assert block["provenance"] == module.PROVENANCE
    named = {name.strip().strip("'") for name in block["names"].split(",")}
    assert named == {row["model_name"] for row in module.CATALOGUE_ROWS}


class TestGpt62HasItsOwnRules:
    """developers.openai.com/api/docs/models/gpt-6.2-*, read 2026-11-18."""

    @pytest.mark.parametrize("name", GPT_6_2)
    def test_none_is_never_offered(self, name: str) -> None:
        """« The API rejects requests that set reasoning effort to none »."""
        profile = resolve_reasoning_profile("openai", name)
        assert profile.levels == PUBLISHED_LADDERS[name]
        assert profile.can_disable is False

    def test_the_older_sol_still_keeps_its_off_switch(self) -> None:
        """The prefix the two names share keeps serving the models that accept ``none``."""
        assert resolve_reasoning_profile("openai", "gpt-6-sol").can_disable is True

    @pytest.mark.parametrize("name", GPT_6_2)
    def test_it_reasons_and_leaves_through_the_responses_api(self, name: str) -> None:
        """« Use it with the Responses API to call tools »."""
        assert is_reasoning_model(name)
        assert is_responses_api_eligible(name)

    @pytest.mark.parametrize("name", GPT_6_2)
    def test_its_static_prefix_carries_a_breakpoint(self, name: str) -> None:
        """Explicit breakpoints for « GPT-5.6 and later », the guide's own examples on Sol."""
        assert supports_cache_breakpoints(name)


class TestGemini4HasItsOwnRules:
    """ai.google.dev/gemini-api/docs/models/gemini-4-* and the thinking guide, 2026-11-18."""

    @pytest.mark.parametrize("name", GEMINI_4)
    def test_its_ladder_is_the_one_its_family_translates(self, name: str) -> None:
        profile = resolve_reasoning_profile("gemini", name)
        assert profile.family == "gemini_level"
        assert profile.levels == PUBLISHED_LADDERS[name]
        assert profile.can_disable is False
        assert profile.supports_budget is False
        assert profile.implicit_level == UNASKED_DEPTH[name]

    def test_xhigh_stays_out_only_while_the_client_cannot_carry_it(self) -> None:
        """Hydrogen accepts ``xhigh``; the Gemini client LIA builds types
        ``thinking_level`` without it and refuses it at construction (checked
        2026-11-18). The day the client carries it, this goes red: offer it then
        -- the rule, the seed row and a migration for the instances in place."""
        from langchain_google_genai import ChatGoogleGenerativeAI

        annotation = ChatGoogleGenerativeAI.model_fields["reasoning_effort"].annotation
        carried = {value for arg in get_args(annotation) for value in get_args(arg)}
        assert {"low", "medium", "high"} <= carried, carried
        assert "xhigh" not in carried, "the Gemini client now carries xhigh: offer it on Hydrogen"


@pytest.mark.parametrize(("model", "limits"), sorted(PUBLISHED_LIMITS.items()))
def test_the_static_window_table_says_what_the_vendor_says(
    model: str, limits: tuple[int, int]
) -> None:
    """The fallback for a row that stays ``declared``."""
    assert get_model_context_window(model) == limits[0]
