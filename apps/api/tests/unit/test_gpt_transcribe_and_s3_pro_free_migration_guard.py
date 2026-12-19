"""The gpt-transcribe / s3-pro-free migration, the seed, the code defaults and the vendors agree.

Read on 2026-12-17. OpenAI shuts its four earlier transcription models down on
2027-02-26 and names ``gpt-transcribe`` their replacement; production had already
retired the two LIA used, so a meeting falling back on OpenAI ran an unpriced
model. Fish Audio's « S3 Pro Free » « replaces s2.1-pro-free »; production renamed
that row on 2026-12-15. ``5c1d8e3a7b29`` carries both to the instances that
upgrade, and the seed holds the same rows for the ones that install.
"""

from __future__ import annotations

import importlib.util
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

from src.core.constants import OPENAI_STT_MODEL_DEFAULT
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.voice.stt.openai_stt import labels_speakers
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_API_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _API_ROOT
    / "alembic"
    / "versions"
    / "2026_12_17_0500-5c1d8e3a7b29_gpt_transcribe_and_s3_pro_free.py"
)
_SEED = _API_ROOT.parents[1] / "infrastructure" / "database" / "seeds" / "llm_pricing_seed.sql"
_SEED_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*(?P<input>[0-9.]+),\s*(?P<cached>NULL|[0-9.]+),\s*"
    r"(?P<output>[0-9.]+),\s*'(?P<unit>[a-z_0-9]+)',\s*'(?P<effective>[^']+)',\s*(?P<active>true|false)\)",
    re.M,
)

GPT_TRANSCRIBE = "gpt-transcribe"
#: developers.openai.com/api/docs/models/gpt-transcribe, read 2026-12-17.
PUBLISHED_PER_MINUTE = Decimal("0.0045")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gpt_transcribe_and_s3_pro_free", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8")


def test_the_migration_chains_after_the_live_models_migration() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("5c1d8e3a7b29", "7f3e2b9c5d14")


def test_the_migrated_row_is_the_seeds_row() -> None:
    module = _load()
    seed_row = {row["model_name"]: row for row in _catalogue_rows()}[GPT_TRANSCRIBE]
    migrated = {
        column: "NULL" if value is None else str(value).lower()
        for column, value in module.CATALOGUE_ROW.items()
    }
    assert migrated == seed_row
    assert (seed_row["provider"], seed_row["kind"]) == ("openai", "audio")
    assert module.PROVENANCE == "declared"


def test_the_tariff_is_the_seeds_only_row_at_the_vendors_price() -> None:
    module = _load()
    [row] = [m for m in _SEED_TARIFF.finditer(_seed_text()) if m["model"] == GPT_TRANSCRIBE]
    assert (row["active"], row["effective"], row["unit"]) == (
        "true",
        module.EFFECTIVE_FROM,
        "per_audio_minute",
    )
    assert Decimal(row["input"]) == Decimal(module.TARIFF.input) == PUBLISHED_PER_MINUTE
    assert row["cached"] == "NULL" and module.TARIFF.cached is None
    assert module.TARIFF.unit == "per_audio_minute"


def test_the_free_fish_model_is_renamed_where_it_was_and_nowhere_else() -> None:
    """The vendor's migration, as production made it: the row keeps its id (its tariffs
    follow it), a slot follows the row, and an existing new name is never overwritten."""
    module = _load()
    assert module.RENAMED == {"s2.1-pro-free": "s3-pro-free"}
    rename = " ".join(str(module.RENAME_MODEL).split())
    assert "SET model_name = :new_name" in rename
    assert "NOT EXISTS (SELECT 1 FROM llm_models WHERE model_name = :new_name)" in rename
    slots = " ".join(str(module.RENAME_SLOTS).split())
    assert "UPDATE llm_config_overrides SET model = :new_name" in slots
    assert "NOT EXISTS (SELECT 1 FROM llm_models WHERE model_name = :old_name)" in slots
    names = {row["model_name"] for row in _catalogue_rows()}
    assert "s3-pro-free" in names and "s2.1-pro-free" not in names
    assert [slot for slot, config in LLM_DEFAULTS.items() if config.model == "s2.1-pro-free"] == []
    assert {slot for slot, config in LLM_DEFAULTS.items() if config.model == "s3-pro-free"} == {
        "voice_tts",
        "radio_voice",
    }


def test_no_free_fish_slot_default_asks_the_latency_its_model_lacks() -> None:
    """« latency: "low" is not available on s3-pro-free » (pricing page, 2026-12-17)."""
    for slot in ("voice_tts", "radio_voice"):
        assert '"latency":"low"' not in (LLM_DEFAULTS[slot].provider_config or ""), slot


def test_nothing_an_administrator_set_is_overridden() -> None:
    module = _load()
    assert "ON CONFLICT (model_name) DO NOTHING" in str(module.INSERT_MODEL)
    tariff = str(module.INSERT_TARIFF)
    assert "NOT EXISTS" in tariff and "p.is_active" in tariff
    reactivation = tariff.split("DO UPDATE", 1)[1]
    assert "price" not in reactivation


class TestTheMeetingFallbackRunsOpenAIsCurrentModel:
    """A meeting that falls back on OpenAI runs a model the bundle prices, and says
    before it records whether that model separates speakers."""

    def test_the_default_is_the_vendors_current_model(self) -> None:
        assert OPENAI_STT_MODEL_DEFAULT == GPT_TRANSCRIBE

    def test_it_labels_no_speaker_and_only_the_diarizing_model_does(self) -> None:
        assert labels_speakers(GPT_TRANSCRIBE) is False
        assert labels_speakers("gpt-4o-transcribe-diarize") is True
