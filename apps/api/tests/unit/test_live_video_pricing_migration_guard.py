"""Guard: the camera rates of the live models, as the migrations and the reference seed write them.

Production never replays the seed bundle, so migration ``c63f9e1ad2b8`` (and each
later live model's own) is what an upgraded instance gets; a fresh install gets the
bundle. If the two drifted, a live model would offer the camera on one instance and
not on the other (ADR-299 amendment 2026-12-04) — the drift class the audio pair's
own guard closes. A rate is in its tariff's unit: per million image tokens, or per
minute of shared video on a time-billed row; and every live tariff states one, 0
where the model takes no camera (amendment 2026-12-18).
"""

from __future__ import annotations

import importlib.util
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_VERSIONS = _API_ROOT / "alembic" / "versions"
_MIGRATION = _VERSIONS / "2026_12_04_1200-c63f9e1ad2b8_live_video_pricing.py"
#: Later migrations that bring a live model with its image rate in their own
#: ``TARIFFS`` rows: the seed's video blocks name their models too.
_LATER_VIDEO_RATES: tuple[Path, ...] = (
    _VERSIONS / "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py",
    _VERSIONS / "2026_12_17_0300-7f3e2b9c5d14_seed_gemini_live_1_duplex_and_realtime_1_mini.py",
    _VERSIONS / "2026_12_18_2210-def90e92e5b5_seed_gpt_live_1_2.py",
)
#: The revision that made every live tariff state its camera rate (``CAMERA_RATES``).
_CAMERA_RATES = (
    _VERSIONS / "2026_12_18_2310-d2e10cbe3dd4_every_live_tariff_states_its_camera_rate.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_VIDEO_BLOCK = re.compile(
    r"UPDATE llm_model_pricing p\s+SET video_input_unit_price = (?P<rate>[0-9.]+)\s+"
    r"FROM llm_models m\s+WHERE m\.id = p\.model_id AND p\.is_active AND m\.model_name IN "
    r"\((?P<names>[^)]*)\);",
    re.S,
)
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?:NULL|[0-9.]+),\s*[0-9.]+,\s*"
    r"'(?P<unit>[a-z_0-9]+)',\s*'[^']+',\s*(?P<active>true|false)\)",
    re.M,
)

#: The vendors' prices of the five rates d2e10cbe3dd4 writes, read 2026-12-18: none for a
#: model that takes no camera; Gemini Live Duplex 1's « $0.015 video » a minute; the OpenAI
#: Realtime API's « Image » row, $5.00 per 1M input tokens.
PUBLISHED_CAMERA_RATES: dict[str, tuple[Decimal, str]] = {
    "gpt-live-1": (Decimal("0"), "per_audio_minute"),
    "gpt-live-1.1": (Decimal("0"), "per_audio_minute"),
    "realtime-1-mini": (Decimal("0"), "per_audio_hour"),
    "gemini-live-duplex-1": (Decimal("0.015"), "per_audio_minute"),
    "gpt-realtime-1.5": (Decimal("5"), "per_1m_tokens"),
}


def _migration(path: Path = _MIGRATION) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migrated_rates() -> dict[str, float]:
    """Every camera rate a migration writes: the first one's, then each later model's own row."""
    rates = dict(_migration().VIDEO_RATES)
    for path in _LATER_VIDEO_RATES:
        for name, tariff in _migration(path).TARIFFS.items():
            if tariff.video_input is not None:
                assert name not in rates, f"{name} is priced by two migrations"
                rates[name] = float(tariff.video_input)
    for name, camera in _migration(_CAMERA_RATES).CAMERA_RATES.items():
        assert name not in rates, f"{name} is priced by two migrations"
        rates[name] = float(camera.rate)
    return rates


def _seeded_rates() -> dict[str, float]:
    seeded: dict[str, float] = {}
    for block in _SEED_VIDEO_BLOCK.finditer(_SEED.read_text(encoding="utf-8")):
        for name in re.findall(r"'([^']+)'", block.group("names")):
            assert name not in seeded, f"{name} is priced twice by the seed"
            seeded[name] = float(block.group("rate"))
    return seeded


def _active_units() -> dict[str, str]:
    """The unit of each model's ACTIVE tariff in the bundle."""
    return {
        row["model"]: row["unit"]
        for row in _SEED_TARIFF.finditer(_SEED.read_text(encoding="utf-8"))
        if row["active"] == "true"
    }


def test_the_migration_chains_after_the_skill_keys() -> None:
    module = _migration()
    assert (module.revision, module.down_revision) == ("c63f9e1ad2b8", "b52e8dafc3c7")


def test_the_seed_writes_exactly_the_migrations_rates() -> None:
    assert len(_migrated_rates()) > len(_migration().VIDEO_RATES), "a later rate went missing"
    assert _seeded_rates() == _migrated_rates()


def test_every_live_tariff_of_the_bundle_states_its_camera_rate() -> None:
    """« Il faut généraliser ce coût vidéo/image » (owner, 2026-12-18): every model of kind
    ``realtime`` with an active tariff in the bundle states its camera rate, 0 when none."""
    active = _active_units()
    live = {
        row["model_name"]
        for row in _catalogue_rows()
        if row["kind"] == "realtime" and row["model_name"] in active
    }
    assert {"gpt-live-1.2", "gemini-live-1", "realtime-1-mini"} <= live, "the census is empty"
    assert live - set(_seeded_rates()) == set()


def _seeing() -> set[str]:
    """The models the bundle's catalogue says take images (``supports_vision``)."""
    return {row["model_name"] for row in _catalogue_rows() if row["supports_vision"] == "true"}


def test_a_positive_rate_is_only_set_where_the_catalogue_says_the_model_sees() -> None:
    """A rate for a model that sees nothing would price a camera nothing sends: such a
    model states 0. The live camera reads the same column (ADR-299 amendment 2026-12-18)."""
    seeing = _seeing()
    priced = {model for model, rate in _migrated_rates().items() if rate > 0}
    assert {"gpt-live-1.2", "gemini-live-1"} <= priced, "the census is empty"
    assert priced - seeing == set()


def test_a_model_that_sees_never_states_a_free_camera_by_default() -> None:
    """0 says « takes no camera »: on a model that sees it would offer the camera for free."""
    seeing = _seeing()
    free = {model for model, rate in _migrated_rates().items() if rate == 0}
    assert {"gpt-live-1", "realtime-1-mini"} <= free, "the census is empty"
    assert free & seeing == set()


def test_the_rate_is_never_written_over_a_typed_one() -> None:
    sql = str(_migration()._SET_VIDEO_RATE)
    for clause in (
        "p.is_active",
        "p.video_input_unit_price IS NULL",
        "p.pricing_unit = CAST('per_1m_tokens' AS pricing_unit_enum)",
    ):
        assert clause in sql, clause


class TestEveryLiveTariffStatesItsCameraRate:
    """Migration d2e10cbe3dd4 (ADR-299 amendment 2026-12-18)."""

    def test_it_chains_after_gpt_live_1_2(self) -> None:
        module = _migration(_CAMERA_RATES)
        assert (module.revision, module.down_revision) == ("d2e10cbe3dd4", "def90e92e5b5")

    def test_it_writes_what_the_vendors_published_in_each_tariffs_unit(self) -> None:
        rates = _migration(_CAMERA_RATES).CAMERA_RATES
        assert {name: (Decimal(c.rate), c.unit) for name, c in rates.items()} == (
            PUBLISHED_CAMERA_RATES
        )
        # Each rate is read in the unit of the bundle's active tariff of its model.
        active = _active_units()
        assert {name: c.unit for name, c in rates.items()} == {name: active[name] for name in rates}

    def test_nothing_typed_and_no_other_unit_is_overwritten(self) -> None:
        module = _migration(_CAMERA_RATES)
        written = str(module.SET_CAMERA_RATE)
        for clause in (
            "p.is_active",
            "p.video_input_unit_price IS NULL",
            "p.pricing_unit = CAST(:unit AS pricing_unit_enum)",
        ):
            assert clause in written, clause
        # The downgrade takes back exactly its own value, never a rate typed since.
        cleared = str(module.CLEAR_CAMERA_RATE)
        assert "p.video_input_unit_price = CAST(:rate AS numeric)" in cleared
