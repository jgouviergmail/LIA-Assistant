"""Guard: the image rates of the live models, as the migration and the reference seed write them.

Production never replays the seed bundle, so migration ``c63f9e1ad2b8`` is what an
upgraded instance gets; a fresh install gets the bundle. If the two drifted, a live
model would offer the camera on one instance and not on the other (ADR-299
amendment 2026-12-04) — the drift class the audio pair's own guard closes.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

from src.domains.live.providers.gemini import GeminiLiveProvider

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT / "alembic" / "versions" / "2026_12_04_1200-c63f9e1ad2b8_live_video_pricing.py"
)
#: Later migrations that bring a live model with its image rate in their own
#: ``TARIFFS`` rows: the seed's video blocks name their models too.
_LATER_VIDEO_RATES: tuple[Path, ...] = (
    _API_ROOT
    / "alembic"
    / "versions"
    / "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py",
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_VIDEO_BLOCK = re.compile(
    r"UPDATE llm_model_pricing p\s+SET video_input_unit_price = (?P<rate>[0-9.]+)\s+"
    r"FROM llm_models m\s+WHERE m\.id = p\.model_id AND p\.is_active AND m\.model_name IN "
    r"\((?P<names>[^)]*)\);",
    re.S,
)


def _migration(path: Path = _MIGRATION) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migrated_rates() -> dict[str, float]:
    """Every image rate a migration writes: this one's, then each later model's own row."""
    rates = dict(_migration().VIDEO_RATES)
    for path in _LATER_VIDEO_RATES:
        for name, tariff in _migration(path).TARIFFS.items():
            if tariff.video_input is not None:
                assert name not in rates, f"{name} is priced by two migrations"
                rates[name] = float(tariff.video_input)
    return rates


def test_the_migration_chains_after_the_skill_keys() -> None:
    module = _migration()
    assert (module.revision, module.down_revision) == ("c63f9e1ad2b8", "b52e8dafc3c7")


def test_the_seed_writes_exactly_the_migrations_rates() -> None:
    seeded: dict[str, float] = {}
    for block in _SEED_VIDEO_BLOCK.finditer(_SEED.read_text(encoding="utf-8")):
        for name in re.findall(r"'([^']+)'", block.group("names")):
            assert name not in seeded, f"{name} is priced twice by the seed"
            seeded[name] = float(block.group("rate"))
    assert len(_migrated_rates()) > len(_migration().VIDEO_RATES), "a later rate went missing"
    assert seeded == _migrated_rates()


def test_an_image_rate_is_only_set_where_the_provider_says_the_model_sees() -> None:
    """A rate for a model that reads no image would price frames nothing sends."""
    provider = GeminiLiveProvider()
    for model in _migrated_rates():
        assert provider.capabilities_of(model).video_input, model


def test_the_rate_is_never_written_over_a_typed_one() -> None:
    sql = str(_migration()._SET_VIDEO_RATE)
    for clause in (
        "p.is_active",
        "p.video_input_unit_price IS NULL",
        "p.pricing_unit = CAST('per_1m_tokens' AS pricing_unit_enum)",
    ):
        assert clause in sql, clause
