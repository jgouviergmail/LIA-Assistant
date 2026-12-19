"""Guard: a live model sees with the same rows on a fresh install and an upgraded one.

The live camera reads the catalogue's ``supports_vision`` (ADR-299 amendment 2026-12-18).
A fresh install takes the reference seed's rows; an upgraded instance holds the rows its
migrations inserted, then the six migration ``d8f3d6a7cb97`` corrected. If the two drifted,
the camera would be offered on a model on one instance and not on the other.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"
_MIGRATION = _VERSIONS / "2026_12_19_0010-d8f3d6a7cb97_a_live_model_sees_by_its_catalogue_row.py"
#: The migrations that inserted a live model, its vision stated on its row.
_LIVE_INSERTS: tuple[Path, ...] = (
    _VERSIONS / "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py",
    _VERSIONS / "2026_12_17_0300-7f3e2b9c5d14_seed_gemini_live_1_duplex_and_realtime_1_mini.py",
    _VERSIONS / "2026_12_18_2210-def90e92e5b5_seed_gpt_live_1_2.py",
)


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_live_rows() -> dict[str, dict[str, str]]:
    """The reference seed's catalogue rows of kind ``realtime``, by model name."""
    return {row["model_name"]: row for row in _catalogue_rows() if row["kind"] == "realtime"}


def _migrated_seeing() -> set[str]:
    """The live models an upgraded instance holds as seeing."""
    seeing = set(_load(_MIGRATION).SEEING_MODELS)
    for path in _LIVE_INSERTS:
        for row in _load(path).CATALOGUE_ROWS:
            if row["kind"] == "realtime" and row["supports_vision"]:
                seeing.add(row["model_name"])
    return seeing


def test_it_chains_after_the_routine_discussion() -> None:
    module = _load(_MIGRATION)
    assert (module.revision, module.down_revision) == ("d8f3d6a7cb97", "1f6c3e8a9b27")


def test_a_fresh_install_and_an_upgraded_one_see_with_the_same_live_models() -> None:
    seed = {name for name, row in _seed_live_rows().items() if row["supports_vision"] == "true"}
    assert {"gpt-live-1.2", "gemini-live-1", "gemini-3.8-live"} <= seed, "the census is empty"
    assert seed == _migrated_seeing()


def test_it_corrects_only_live_rows_of_the_seed_under_their_provider() -> None:
    rows = _seed_live_rows()
    for name, provider in _load(_MIGRATION).SEEING_MODELS.items():
        assert rows[name]["provider"] == provider, name


def test_it_moves_only_a_no_and_its_downgrade_only_a_yes() -> None:
    module = _load(_MIGRATION)
    for statement, clause in (
        (module.SET_SEES, "AND NOT supports_vision"),
        (module.SET_BLIND, "AND supports_vision"),
    ):
        sql = str(statement)
        assert clause in sql
        assert "provider = CAST(:provider AS llm_provider_enum)" in sql
        assert "model_name = :model_name" in sql
