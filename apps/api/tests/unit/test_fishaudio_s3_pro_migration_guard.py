"""The Fish Audio S3 Pro migration, the reference seed and the vendor's pages agree.

The model was read on Fish Audio's own pages on 2026-12-02, the day it was
released: the pricing table and the API reference (docs.fish.audio). Production
never replays the seed bundle, so ``c7b3ae4fe3ed`` carries the row and its
tariff to the instances that upgrade; two copies of the same row drift unless
something holds them equal.

The request named an ``s3-pro-free`` model. The vendor publishes none: its TTS
``model`` header knows ``s3-pro`` alone in the S3 generation, and a name it does
not know « falls back to s2.1-pro », which serves and bills it. A free S3 row
would price at nothing what the vendor bills, so none may be seeded.
"""

from __future__ import annotations

import importlib.util
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config import speech_validation
from src.domains.voice.families import TtsBilling, billed_text_units, family_of
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT / "alembic" / "versions" / "2026_12_02_1830-c7b3ae4fe3ed_seed_fishaudio_s3_pro.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

S3_PRO = "s3-pro"

#: Read 2026-12-02 on docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits:
#: « s3-pro (recommended) | $15.00 / M UTF-8 bytes » -- the S2 models' price.
#: (input, cache read, output) in USD per million billed units.
PUBLISHED_PRICE: tuple[Decimal, Decimal | None, Decimal] = (Decimal("15"), None, Decimal("0"))
#: Every Fish Audio synthesis row carries its billed unit (UTF-8 bytes) as tokens.
PUBLISHED_UNIT = "per_1m_tokens"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_fishaudio_s3_pro", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_seed_text(value: object) -> str:
    """How the seed's VALUES tuple spells a migration value."""
    return "NULL" if value is None else str(value).lower()


def _decimal(text: str | None) -> Decimal | None:
    """A price as a number: ``NULL``/None is the absence of a price, never zero."""
    if text is None or text == "NULL":
        return None
    return Decimal(text)


def _bundle_rows(name: str) -> list[re.Match[str]]:
    return [
        match
        for match in _SEED_TARIFF.finditer(_SEED.read_text(encoding="utf-8"))
        if match.group("model") == name
    ]


def test_the_migration_chains_after_the_gpt_live_1_1_and_gemini_4_neon_migration() -> None:
    module = _load()
    assert module.revision == "c7b3ae4fe3ed"
    assert module.down_revision == "3cb8a9b75bd0"


def test_the_migrated_catalogue_row_equals_its_seed_row() -> None:
    row = _load().CATALOGUE_ROW
    seed_row = {seeded["model_name"]: seeded for seeded in _catalogue_rows()}.get(S3_PRO)
    assert seed_row is not None, "s3-pro is migrated but not seeded"
    assert set(row) == set(seed_row)
    mismatches = {
        column: (value, seed_row[column])
        for column, value in row.items()
        if _as_seed_text(value) != seed_row[column]
    }
    assert mismatches == {}


def test_the_tariff_is_the_seed_bundles_only_row_for_the_model() -> None:
    """One row, active, dated like the migration: a fresh install, where the
    migration runs first, and the bundle's upsert land on the same row."""
    module = _load()
    [bundle] = _bundle_rows(S3_PRO)
    assert bundle.group("active") == "true"
    assert bundle.group("effective") == module.EFFECTIVE_FROM
    assert bundle.group("unit") == module.TARIFF.unit
    assert tuple(_decimal(bundle.group(column)) for column in ("input", "cached", "output")) == (
        _decimal(module.TARIFF.input),
        _decimal(module.TARIFF.cached),
        _decimal(module.TARIFF.output),
    )


def test_the_row_carries_what_the_vendor_published() -> None:
    module = _load()
    tariff = module.TARIFF
    assert (_decimal(tariff.input), _decimal(tariff.cached), _decimal(tariff.output)) == (
        PUBLISHED_PRICE
    )
    assert tariff.unit == PUBLISHED_UNIT
    row = module.CATALOGUE_ROW
    assert (row["provider"], row["kind"], row["is_active"]) == ("fishaudio", "tts", True)
    # The vendor states no request length: the column default, vouched for by nobody.
    assert module.PROVENANCE == "declared"


def test_no_free_s3_model_is_seeded_or_migrated() -> None:
    """The vendor publishes none; a free row would price at nothing what it bills."""
    seed = _SEED.read_text(encoding="utf-8")
    free_s3 = re.compile(r"'s3[^']*-free'")
    assert free_s3.search(seed) is None
    assert free_s3.search(_MIGRATION.read_text(encoding="utf-8")) is None


def test_the_bundle_vouches_for_nothing_about_it() -> None:
    """Both doors leave the row ``declared``: no provenance block names it."""
    vouched = re.findall(
        r"SET capability_provenance = '\w+'\s+WHERE model_name = '([^']+)'",
        _SEED.read_text(encoding="utf-8"),
    )
    assert S3_PRO not in vouched


def test_nothing_an_administrator_set_is_overridden() -> None:
    """A curated catalogue row stands, and so does a price already active."""
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff


class TestTheSpeechSlotsReadItAsTheVendorBillsIt:
    """What a slot configured on it records: one synthesis, billed per UTF-8 byte."""

    def test_its_family_counts_the_bytes_the_vendor_bills(self) -> None:
        family = family_of("fishaudio")
        assert family is not None and family.billing is TtsBilling.UTF8_BYTES
        # « é » is one character and two billed bytes.
        assert billed_text_units("fishaudio", "Café") == 5

    def test_a_synthesis_slot_reads_its_tariff_unit(self) -> None:
        """A tariff in a unit the recorder cannot read would bill every line at zero."""
        assert PUBLISHED_UNIT in speech_validation._PRICED_UNITS[LLMModelKindEnum.tts]
