"""Guard: the live and speech pricing migrations and the reference seed describe the same rows.

Production never replays the seed bundle, so migration ``f1a3c5e7b9d2`` is what
an upgraded instance gets; a fresh install gets the bundle. If the two
drifted, the same live model would be priced two ways depending on how the
instance was born — the defect class ADR-228 closed for the chat models, and
the reason the deepseek-flash migration carries the same guard.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

from src.infrastructure.llm.catalogue.vendor_announcements import VENDOR_SHUTDOWNS
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows
from tests.unit.seed_extraction import retired_by_the_operator

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
#: Every migration that prices live or speech models, with the head it chains
#: after — the ElevenLabs agents row joined in ADR-300 wave 4, Fish Audio in ADR-345.
_MIGRATIONS: dict[str, tuple[str, str]] = {
    "2026_09_19_1500-f1a3c5e7b9d2_live_audio_pricing.py": ("f1a3c5e7b9d2", "d7f2a4c6e8b1"),
    "2026_09_19_2100-b7d1e3f5a9c2_elevenlabs_live_pricing.py": ("b7d1e3f5a9c2", "f1a3c5e7b9d2"),
    # The agents priced under their voice model (review 2026-09-20): the flat row retired.
    "2026_09_20_1200-a4c8e1f7b3d5_elevenlabs_v3_conversational_pricing.py": (
        "a4c8e1f7b3d5",
        "c9e2a4b6d8f1",
    ),
    # Fish Audio's speech models, and the ElevenLabs v4 pair the seed alone carried (ADR-345).
    "2026_10_14_1100-a9326a120b55_fishaudio_speech_catalogue.py": (
        "a9326a120b55",
        "cec87eda4868",
    ),
}
_AUDIO_MIGRATION = "2026_09_19_1500-f1a3c5e7b9d2_live_audio_pricing.py"
#: Later migrations that bring a live model with its audio pair in their own
#: ``TARIFFS`` rows: the seed's one audio block names their models too.
_LATER_AUDIO_PAIRS: tuple[str, ...] = (
    "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py",
    "2026_12_17_0300-7f3e2b9c5d14_seed_gemini_live_1_duplex_and_realtime_1_mini.py",
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
#: Later migrations that RENAME a row an earlier one wrote (``RENAMED``, old name first):
#: the seed holds the row under its new name, the earlier migration under the old one.
_LATER_RENAMES: tuple[str, ...] = (
    "2026_12_17_0500-5c1d8e3a7b29_gpt_transcribe_and_s3_pro_free.py",
)
#: The later migration that says which live rows SEE (``SEEING_MODELS``): the live camera
#: reads ``supports_vision`` (ADR-299 amendment 2026-12-18), so the seed holds « yes » where
#: an earlier migration inserted the row blind.
_LATER_VISION = "2026_12_19_0010-d8f3d6a7cb97_a_live_model_sees_by_its_catalogue_row.py"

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


def _load_migration(file_name: str = _AUDIO_MIGRATION) -> ModuleType:
    path = _API_ROOT / "alembic" / "versions" / file_name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migrated = pytest.mark.parametrize("file_name", sorted(_MIGRATIONS))


def _seed_tariffs() -> list[re.Match[str]]:
    return list(_SEED_TARIFF.finditer(_SEED.read_text(encoding="utf-8")))


def _later_migrations(file_name: str) -> list[str]:
    return [name for name in sorted(_MIGRATIONS) if name > file_name]


def _retired_by_a_later_migration(file_name: str) -> set[str]:
    """The tariffs a LATER migration of the chain retired (``SUPERSEDED``): no longer active in the seed."""
    return {
        model_name
        for name in _later_migrations(file_name)
        for model_name in getattr(_load_migration(name), "SUPERSEDED", {})
    }


def _seed_name(model_name: str) -> str:
    """The name the seed holds a migrated row under: its last rename, or its own."""
    for file_name in _LATER_RENAMES:
        model_name = _load_migration(file_name).RENAMED.get(model_name, model_name)
    return model_name


def _deactivated_by_a_later_migration(file_name: str) -> set[str]:
    """The CATALOGUE rows a later migration deactivated (``RETIRED_CATALOGUE``): ``is_active`` false in the seed."""
    return {
        model_name
        for name in _later_migrations(file_name)
        for model_name in getattr(_load_migration(name), "RETIRED_CATALOGUE", ())
    }


def _seen_since() -> frozenset[str]:
    """The live rows the later vision correction says take images."""
    return frozenset(_load_migration(_LATER_VISION).SEEING_MODELS)


def _decimal_or_none(raw: str) -> float | None:
    return None if raw == "NULL" else float(raw)


@migrated
def test_the_migration_chains_after_its_declared_head(file_name: str) -> None:
    module = _load_migration(file_name)
    revision, down_revision = _MIGRATIONS[file_name]
    assert module.revision == revision
    assert module.down_revision == down_revision


@migrated
def test_every_migrated_catalogue_row_equals_the_seed_row(file_name: str) -> None:
    module = _load_migration(file_name)
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    deactivated = _deactivated_by_a_later_migration(file_name)
    seeing = _seen_since()
    for model_name, (provider, _tariff) in module.LIVE_MODELS.items():
        seed_row = seed_rows[_seed_name(model_name)]
        assert seed_row["provider"] == provider, model_name
        declared = {
            **module.CATALOGUE_DEFAULTS,
            **getattr(module, "CATALOGUE_OVERRIDES", {}).get(model_name, {}),
        }
        for column, value in declared.items():
            if column == "is_active" and (
                model_name in deactivated or retired_by_the_operator(model_name, column)
            ):
                # A later migration took the row out of the catalogue on purpose
                # (the agents platform is no model of ours), or the operator did
                # in production; the seed says so.
                assert seed_row[column] == "false", model_name
                continue
            if column == "supports_vision" and _seed_name(model_name) in seeing:
                # The later correction says the row sees: the camera reads it, the seed says so.
                assert seed_row[column] == "true", model_name
                continue
            expected = "NULL" if value is None else str(value).lower()
            assert seed_row[column] == expected, (model_name, column)


@migrated
def test_every_migrated_tariff_equals_the_seed_bundle_row_at_its_date(file_name: str) -> None:
    module = _load_migration(file_name)
    rows = {(m.group("model"), m.group("effective")): m for m in _seed_tariffs()}
    for model_name, (_provider, tariff) in module.LIVE_MODELS.items():
        if model_name in _retired_by_a_later_migration(file_name):
            continue  # a later migration retired this row on purpose; its own history test holds it
        bundle = rows[(_seed_name(model_name), module.EFFECTIVE_FROM)]
        assert bundle.group("unit") == tariff["unit"], model_name
        assert float(bundle.group("input")) == tariff["input"], model_name
        assert _decimal_or_none(bundle.group("cached")) == tariff["cached"], model_name
        assert float(bundle.group("output")) == tariff["output"], model_name


def _later_audio_pairs() -> dict[str, tuple[float, float]]:
    """The audio pair each later live model's migration writes in its tariff row."""
    pairs: dict[str, tuple[float, float]] = {}
    for file_name in _LATER_AUDIO_PAIRS:
        for name, tariff in _load_migration(file_name).TARIFFS.items():
            if tariff.audio_input is not None:
                pairs[name] = (float(tariff.audio_input), float(tariff.audio_output))
    return pairs


def test_the_seeds_audio_block_names_exactly_the_models_the_migrations_pair() -> None:
    """The bundle's temp table has no audio columns: the pair lives in ONE UPDATE block,
    which names every model a migration pairs -- the first wave's and every later one's."""
    module = _load_migration()
    seed = _SEED.read_text(encoding="utf-8")
    block = _SEED_AUDIO_BLOCK.search(seed)
    assert block is not None, "the seed carries no audio-rate block"
    assert len(_SEED_AUDIO_BLOCK.findall(seed)) == 1, "a second audio block escapes this guard"
    named = set(re.findall(r"'([^']+)'", block.group("names")))
    paired = {
        name: (tariff["audio_input"], tariff["audio_output"])
        for name, (_provider, tariff) in module.LIVE_MODELS.items()
        if tariff["audio_input"] is not None
    }
    later = _later_audio_pairs()
    assert later, "a later live model's migration no longer declares its audio pair"
    assert not set(later) & set(paired), "a model is paired by two migrations"
    paired.update(later)
    assert named == set(paired)
    for name, (audio_input, audio_output) in paired.items():
        assert float(block.group("input")) == audio_input, name
        assert float(block.group("output")) == audio_output, name


@migrated
def test_a_minute_billed_live_model_declares_no_audio_pair(file_name: str) -> None:
    module = _load_migration(file_name)
    for name, (_provider, tariff) in module.LIVE_MODELS.items():
        if tariff["unit"] != "per_1m_tokens":
            assert tariff["audio_input"] is None and tariff["audio_output"] is None, name
        else:
            assert (tariff["audio_input"] is None) == (tariff["audio_output"] is None), name


@pytest.mark.parametrize(
    "file_name",
    [name for name in sorted(_MIGRATIONS) if hasattr(_load_migration(name), "SUPERSEDED")],
)
def test_the_superseded_row_is_kept_as_history_in_the_seed(file_name: str) -> None:
    """The bundle retires the old tariff (is_active=false) rather than deleting it."""
    module = _load_migration(file_name)
    for model_name, old in module.SUPERSEDED.items():
        history = [
            m
            for m in _seed_tariffs()
            if m.group("model") == model_name and m.group("effective") == old["effective_from"]
        ]
        assert len(history) == 1, model_name
        assert history[0].group("active") == "false"
        assert float(history[0].group("input")) == old["input"]
        assert float(history[0].group("output")) == old["output"]


@pytest.mark.parametrize(
    "file_name",
    [name for name in sorted(_MIGRATIONS) if hasattr(_load_migration(name), "RETIRED_CATALOGUE")],
)
def test_a_retired_catalogue_row_is_kept_inactive_in_the_seed(file_name: str) -> None:
    """The agents platform leaves the catalogue as history (is_active=false), never deleted."""
    module = _load_migration(file_name)
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    for model_name in module.RETIRED_CATALOGUE:
        assert seed_rows[model_name]["is_active"] == "false", model_name
        # No active tariff may stand under a row no slot can run.
        active = [
            m
            for m in _seed_tariffs()
            if m.group("model") == model_name and m.group("active") == "true"
        ]
        assert active == [], model_name


def test_the_tariff_insert_never_overrides_an_administered_price() -> None:
    sql = str(_load_migration()._INSERT_TARIFF)
    assert "NOT EXISTS" in sql and "p.is_active" in sql
    assert "ON CONFLICT (model_id, effective_from) DO UPDATE" in sql
    assert "SET is_active = true" in sql


def test_the_superseded_retirement_matches_the_whole_old_row() -> None:
    """Only OUR old row is retired: an administered price standing at that instant stays."""
    sql = str(_load_migration()._RETIRE_SUPERSEDED)
    for column in (
        "p.effective_from = ",
        "p.input_unit_price = ",
        "p.cached_input_unit_price IS NULL",
        "p.output_unit_price = ",
        "p.audio_input_unit_price IS NULL",
        "p.audio_output_unit_price IS NULL",
    ):
        assert column in sql, column


def test_the_catalogue_insert_never_overrides_an_existing_row() -> None:
    sql = str(_load_migration()._INSERT_MODEL)
    assert "ON CONFLICT (model_name) DO NOTHING" in sql


_SEED_DEPRECATION_BLOCK = re.compile(
    r"UPDATE llm_models m\s+SET deprecation_date = CAST\(v\.shutdown AS date\)\s+FROM \(VALUES"
    r"(?P<rows>.*?)\) AS v\(model_name, shutdown\)",
    re.S,
)


@migrated
def test_every_migrated_retirement_date_is_the_seeds(file_name: str) -> None:
    """A date the vendor states reaches a fresh install and an upgraded one alike."""
    module = _load_migration(file_name)
    stated: dict[str, str | None] = {}
    for block in _SEED_DEPRECATION_BLOCK.finditer(_SEED.read_text(encoding="utf-8")):
        for name, date in re.findall(r"\('([^']+)',\s*(NULL|'[^']+')\)", block.group("rows")):
            stated[name] = None if date == "NULL" else date.strip("'")
    for model_name, deprecation_date in getattr(module, "DEPRECATIONS", {}).items():
        assert stated.get(model_name) == deprecation_date, model_name


#: The live models offered on a token tariff WITH a cache price, each with the day its
#: vendor's page was read to state ONE discount for every modality. The meter bills a
#: cached token of any modality at the text pair's ratio (``live/pricing.cache_ratio``):
#: a vendor whose audio cache is discounted otherwise (OpenAI's realtime models: text
#: 4.00 cached 0.40, audio 32.00 cached 0.40) would be billed wrong by it.
_ONE_CACHE_DISCOUNT_READ: dict[str, str] = {"gemini-live-1": "2026-12-17"}


def test_a_cache_price_on_an_offered_live_tariff_was_read_as_one_discount() -> None:
    """A live model is offered on tokens when the seed pairs it with audio; one whose
    active tariff gains a cache price is declared here once its vendor was read, or the
    meter would apply a ratio nobody checked to its audio and its video."""
    seed = _SEED.read_text(encoding="utf-8")
    block = _SEED_AUDIO_BLOCK.search(seed)
    assert block is not None
    paired = set(re.findall(r"'([^']+)'", block.group("names")))
    cached = {
        row.group("model")
        for row in _seed_tariffs()
        if row.group("active") == "true"
        and row.group("cached") != "NULL"
        and row.group("model") in paired
    }
    assert cached == set(_ONE_CACHE_DISCOUNT_READ)


def test_the_fish_retirement_dates_are_the_vendors_announcements() -> None:
    """Only what the vendor announced as a retirement is dated (ADR-345): the free
    model's end of no-cost window is a price, and the admin reads this column as
    « the provider published a retirement date »."""
    module = _load_migration("2026_10_14_1100-a9326a120b55_fishaudio_speech_catalogue.py")
    announced = {
        model: day.isoformat()
        for (provider, model), day in VENDOR_SHUTDOWNS.items()
        if provider == "fishaudio" and day is not None
    }
    assert module.DEPRECATIONS == announced
