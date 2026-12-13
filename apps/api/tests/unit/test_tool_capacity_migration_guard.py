"""The tool capacity a migration carries is the seed bundle's (ADR-404).

Production never replays the seed bundle, so ``fe468ff245d8`` carries the qualification
to the instances that upgrade, and the bundle's own block sets the rows a fresh install
inserts after it. Two copies of one list drift unless something holds them equal.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT / "alembic" / "versions" / "2026_12_07_1200-fe468ff245d8_llm_models_tool_capacity.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_BLOCK = "-- How many tools each model takes (ADR-404)"
_ROW = re.compile(r"^\s*\('(?P<provider>[a-z]+)', '(?P<model>[^']+)', .*'(?P<kind>[a-z]+)', ", re.M)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("llm_models_tool_capacity", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


def _seed_lists() -> tuple[set[str], int, set[str]]:
    text = _SEED.read_text(encoding="utf-8")
    block = text[text.index(_BLOCK) :]
    deferred, ceiling = re.findall(r"WHERE model_name IN \((.*?)\)\n", block, re.S)[:2]
    value = re.search(r"SET max_tools = (\d+)", block)
    assert value is not None
    names = lambda listing: set(re.findall(r"'([^']+)'", listing))  # noqa: E731
    return names(deferred), int(value.group(1)), names(ceiling)


def test_it_follows_the_last_head() -> None:
    assert MIGRATION.down_revision == "e7b3c9d1f5a2"


def test_the_bundle_qualifies_the_same_models_with_the_same_ceiling() -> None:
    deferred, ceiling, capped = _seed_lists()

    assert deferred == set(MIGRATION.DEFERRED_TOOL_MODELS)
    assert ceiling == MIGRATION.MEASURED_MAX_TOOLS
    assert capped == set(MIGRATION.CEILING_MODELS)


def test_every_qualified_model_is_a_tool_calling_chat_row_of_the_bundle() -> None:
    rows = {row["model"]: row for row in _ROW.finditer(_SEED.read_text(encoding="utf-8"))}

    for model in (*MIGRATION.DEFERRED_TOOL_MODELS, *MIGRATION.CEILING_MODELS):
        assert model in rows, model
        assert rows[model]["kind"] == "chat", model


def test_the_bundle_only_sets_the_rows_it_inserts() -> None:
    text = _SEED.read_text(encoding="utf-8")
    block = text[text.index(_BLOCK) : text.index("-- The bundle is materialised once")]

    assert block.count("AND model_name IN (SELECT model_name FROM _lia_inserted_models)") == 2


def test_every_deferring_model_belongs_to_a_provider_lia_defers_for() -> None:
    """A flag LIA has no mechanism for would be inert: the write path refuses it too."""
    from src.infrastructure.llm.tool_deferral import deferral_mechanism

    rows = {row["model"]: row for row in _ROW.finditer(_SEED.read_text(encoding="utf-8"))}

    for model in MIGRATION.DEFERRED_TOOL_MODELS:
        assert deferral_mechanism(rows[model]["provider"]) is not None, model
