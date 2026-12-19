"""The Jev 1.16 migration, the seed, the code's default and the vendor agree.

``jev-1.16.0`` was read on its vendor's pages on 2026-12-18 (docs.typesafe.ai/models
and its changelog, typesafe.ai/pricing). Production never replays the seed bundle, so
``511082d5b06a`` carries the row and its tariff to the instances that upgrade; two
copies of one row drift unless something holds them equal.

Two more things are held here. The price is the vendor's STANDARD rate: its launch
rate, half of it through 2026-12-31, is deliberately not recorded. And the model answers
the contract of the version it follows, so its row is that version's but for its name.
That the decision slots run it by default, with the gates read on it, is held where the
gates are (``test_jev_gates.py``).
"""

from __future__ import annotations

import importlib.util
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy.sql.elements import TextClause

from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _API_ROOT / "alembic" / "versions" / "2026_12_18_1320-511082d5b06a_seed_jev_1_16.py"
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

JEV_1_16 = "jev-1.16.0"
#: The version it follows, whose contract it answers unchanged.
JEV_1_14 = "jev-1.14.0"

#: typesafe.ai/pricing, read 2026-12-18: « Jev costs $0.042 per million input tokens.
#: Output tokens are free. »
STANDARD_RATE = Decimal("0.042")
#: The same page: « 50% off input tokens », « jev-1.16.0 only, through Dec 31, 2026 (UTC). »
LAUNCH_RATE = STANDARD_RATE / 2
#: docs.typesafe.ai/models: 32K tokens for the state and any one question; a decision
#: writes no text, so the output cell is the catalogue's placeholder.
LIMITS = (32_000, 1)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_jev_1_16", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_seed_text(value: Any) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    return "NULL" if value is None else str(value).lower()


def _decimal(text: str | None) -> Decimal | None:
    """A price as a number: ``NULL``/None is the absence of a price, never zero."""
    return None if text is None or text == "NULL" else Decimal(text)


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8")


def _bundle_rows(model: str) -> list[re.Match[str]]:
    return [match for match in _SEED_TARIFF.finditer(_seed_text()) if match["model"] == model]


def _prices(row: re.Match[str]) -> tuple[Decimal | None, Decimal | None, Decimal | None, str]:
    return (_decimal(row["input"]), _decimal(row["cached"]), _decimal(row["output"]), row["unit"])


def test_the_migration_is_pinned_in_the_chain() -> None:
    module = _load()
    assert module.revision == "511082d5b06a"
    assert module.down_revision == "054a81f4e24f"
    assert module.EFFECTIVE_FROM == "2026-12-18T00:00:00+00:00"
    assert module.EFFECTIVE_FROM_AT == datetime.fromisoformat(module.EFFECTIVE_FROM)


def test_the_migrated_catalogue_row_equals_its_seed_row() -> None:
    module = _load()
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert [row["model_name"] for row in module.CATALOGUE_ROWS] == [JEV_1_16]
    [row] = module.CATALOGUE_ROWS
    seed_row = seed_rows.get(JEV_1_16)
    assert seed_row is not None, "the model is migrated but not seeded"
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
    assert set(module.TARIFFS) == {JEV_1_16}
    tariff = module.TARIFFS[JEV_1_16]
    [bundle] = _bundle_rows(JEV_1_16)
    assert bundle["active"] == "true"
    assert bundle["effective"] == module.EFFECTIVE_FROM
    assert _prices(bundle) == (
        _decimal(tariff.input),
        _decimal(tariff.cached),
        _decimal(tariff.output),
        tariff.unit,
    )


def test_the_row_carries_what_the_vendor_published() -> None:
    module = _load()
    [row] = module.CATALOGUE_ROWS
    assert row["provider"] == "typesafe"
    assert row["kind"] == "decision"
    assert (row["max_input_tokens"], row["max_output_tokens"]) == LIMITS
    assert row["is_active"] is True
    # A native decision: no chat capability, and no image either — the vendor serves
    # images behind an opt-in header the native client never sends.
    assert row["is_reasoning_model"] is False
    assert row["reasoning_enum_values"] is None and row["reasoning_doc_i18n_key"] is None
    capabilities = {
        column: value for column, value in row.items() if column.startswith("supports_")
    }
    assert capabilities and set(capabilities.values()) == {False}
    assert module.PROVENANCE == {JEV_1_16: "verified"}
    assert module.model_params(row)["capability_provenance"] == "verified"


def test_the_price_is_the_standard_rate_never_the_launch_rate() -> None:
    """The owner asked for no discount: until 2026-12-31 the vendor bills half of what
    the instance records, and from the next day exactly this."""
    tariff = _load().TARIFFS[JEV_1_16]
    assert (_decimal(tariff.input), tariff.cached, _decimal(tariff.output), tariff.unit) == (
        STANDARD_RATE,
        None,
        Decimal("0"),
        "per_1m_tokens",
    )
    assert _decimal(tariff.input) == 2 * LAUNCH_RATE
    for row in _bundle_rows(JEV_1_16):
        assert _decimal(row["input"]) != LAUNCH_RATE


def test_it_answers_the_contract_and_the_rate_of_the_version_it_follows() -> None:
    """Same contexts, same request, same standard rate: its seed row is that version's
    but for its name, and its tariff that version's but for its date."""
    seed_rows = {row["model_name"]: row for row in _catalogue_rows()}
    assert {**seed_rows[JEV_1_16], "model_name": JEV_1_14} == seed_rows[JEV_1_14]
    [new] = _bundle_rows(JEV_1_16)
    [old] = [row for row in _bundle_rows(JEV_1_14) if row["active"] == "true"]
    assert _prices(new) == _prices(old)


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, a price already active stands, and no stored
    slot is retargeted: the model a slot runs is its administrator's word."""
    module = _load()
    assert " ".join(str(module.INSERT_MODEL).split()).endswith(
        "ON CONFLICT (model_name) DO NOTHING"
    )
    tariff = " ".join(str(module.INSERT_TARIFF).split())
    assert (
        "AND NOT EXISTS ( SELECT 1 FROM llm_model_pricing p "
        "WHERE p.model_id = m.id AND p.is_active )"
    ) in tariff
    # A row a downgrade retired comes back; its prices are never rewritten.
    assert tariff.split("ON CONFLICT (model_id, effective_from) DO UPDATE", 1)[1].strip() == (
        "SET is_active = true, updated_at = NOW()"
    )
    for statement in (module.INSERT_MODEL, module.INSERT_TARIFF, module.RETIRE_TARIFF):
        assert "llm_config_overrides" not in str(statement)
        assert not re.search(r"\b(?:DELETE|TRUNCATE)\b", str(statement), re.I)


def test_the_bundle_vouches_for_the_row_only_where_it_inserted_it() -> None:
    block = re.search(
        r"UPDATE llm_models\s+SET capability_provenance = '(?P<provenance>\w+)'\s+"
        r"WHERE model_name = '(?P<name>[^']+)'\s+"
        r"AND model_name IN \(SELECT model_name FROM _lia_inserted_models\)\s+"
        r"AND capability_provenance = 'declared';",
        _seed_text().split("-- Read on its vendor's pages on 2026-12-18")[1],
    )
    assert block is not None, "the seed no longer vouches for the row it inserts"
    assert (block["name"], block["provenance"]) == (JEV_1_16, _load().PROVENANCE[JEV_1_16])


class _Recorded:
    """A statement's result, as far as the migration reads it."""

    rowcount = 1


def test_an_upgrade_adds_and_a_downgrade_only_retires_the_tariff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load()
    executed: list[tuple[TextClause, dict[str, Any]]] = []

    class RecordingConnection:
        def execute(self, statement: TextClause, params: dict[str, Any]) -> _Recorded:
            executed.append((statement, params))
            return _Recorded()

    monkeypatch.setattr(module.op, "get_bind", RecordingConnection)
    module.upgrade()
    [row] = module.CATALOGUE_ROWS
    assert executed == [
        (module.INSERT_MODEL, module.model_params(row)),
        (module.INSERT_TARIFF, module.tariff_params(JEV_1_16, module.TARIFFS[JEV_1_16])),
    ]
    executed.clear()
    module.downgrade()
    # The catalogue row stays: an administrator may have set a slot on it since.
    assert executed == [
        (
            module.RETIRE_TARIFF,
            {"model_name": JEV_1_16, "effective_from": module.EFFECTIVE_FROM_AT},
        )
    ]
