"""The JEV registry declares the usages that remain, each with its own switch and slot."""

import ast
import re
from dataclasses import replace
from pathlib import Path

import pytest

from src.core.constants import (
    JEV_OBSERVATION_WINDOW_DAYS,
    JEV_PASSAGE_RERANK_OBSERVED_SEARCHES,
)
from src.domains.agents.services.engine_resolution import SHAPE_VERDICTS, EngineReason
from src.domains.llm_config import jev_registry
from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY
from src.domains.llm_config.jev_gates import JEV_GATES
from src.domains.llm_config.jev_registry import (
    JEV_USAGES,
    JevUsage,
    ObservationWindow,
    assert_jev_registry_complete,
)
from src.domains.system_settings.models import SystemSettingKey
from src.domains.system_settings.registry import SETTING_SPECS
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_PREVIEW_KINDS = ("email", "event", "task", "file", "reminder", "ticket", "mcp", "document")
_SRC = Path(__file__).resolve().parents[4] / "src"
_CONSULTATION = "domains/agents/services/planner/jev_consultation.py"
_CLASSIFICATION = "domains/agents/services/qualification/service.py"
_MEMORY_SELECTION = "domains/agents/services/memory_selection.py"
#: Where each usage's outcome words are spelled: the module that counts them, or the one
#: whose vocabulary it files (the engine's reasons, the runtime's own « success »).
_SPELLED_IN: dict[JevUsage, str] = {
    JevUsage.MEETING_TEMPLATE: "infrastructure/llm/jev_runtime.py",
    JevUsage.RADIO_VERIFICATION: "domains/radio/jev_checker.py",
    JevUsage.CONSULTATION_PATH: _CONSULTATION,
    JevUsage.CONSULTATION_BOUNDED: _CONSULTATION,
    JevUsage.HITL_EXCLUSION: "domains/agents/services/hitl/jev_item_filter.py",
    JevUsage.MEMORY_REFERENCE_PRESENCE: "domains/agents/services/analysis/jev_memory_presence.py",
    JevUsage.HITL_REJECTION: "domains/agents/services/hitl/jev_rejection.py",
    JevUsage.PARAMETER_KIND: "domains/agents/semantic/jev_value_kind.py",
    JevUsage.EMAIL_CLASSIFICATION: _CLASSIFICATION,
    JevUsage.EVENT_CLASSIFICATION: _CLASSIFICATION,
    JevUsage.EXECUTION_MODE: "domains/agents/services/engine_resolution.py",
    JevUsage.NEWS_CATEGORIES: "domains/news/labels/automatic.py",
    JevUsage.MEMORY_PIN: "domains/agents/services/memory_pin_judgement.py",
    JevUsage.STORY_REPEAT: "domains/interests/story_repeat.py",
    JevUsage.PSYCHE_APPRAISAL: "domains/agents/services/jev_psyche_appraisal.py",
    JevUsage.PASSAGE_RERANK_OBSERVATION: "domains/rag_spaces/jev_rerank.py",
    JevUsage.PASSAGE_RERANK: "domains/rag_spaces/jev_rerank.py",
    JevUsage.MEMORY_SELECTION: _MEMORY_SELECTION,
}


def _words_spelled(module: str) -> set[str]:
    """Every string a module writes as a literal."""
    tree = ast.parse((_SRC / module).read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_retired_preview_usages_are_gone() -> None:
    """ADR-374: the eight collection previews leave with their switch and slot."""
    retired_usages = {f"filter_{kind}" for kind in _PREVIEW_KINDS}
    retired_keys = {f"JEV_FILTER_{kind.upper()}_ENABLED" for kind in _PREVIEW_KINDS}
    retired_slots = {f"jev_filter_{kind}" for kind in _PREVIEW_KINDS}

    assert not {usage.value for usage in JevUsage} & retired_usages
    assert not {key.name for key in SystemSettingKey} & retired_keys
    assert not (set(LLM_TYPES_REGISTRY) | set(LLM_DEFAULTS)) & retired_slots
    assert_jev_registry_complete()


def test_every_remaining_usage_owns_a_declared_switch_and_slot() -> None:
    for usage, spec in JEV_USAGES.items():
        assert spec.setting_key in SETTING_SPECS, usage
        assert spec.llm_type in LLM_TYPES_REGISTRY and spec.llm_type in LLM_DEFAULTS, usage


def test_frontend_accepts_every_registered_usage() -> None:
    source = (repo_root_or_skip() / "apps/web/src/types/jev.ts").read_text(encoding="utf-8")
    declaration = re.search(r"export type JevUsage\s*=([^;]+);", source)
    assert declaration is not None, "The frontend must declare its native usage contract"
    assert set(re.findall(r"'([^']+)'", declaration[1])) == {usage.value for usage in JevUsage}


def test_a_usage_that_concludes_on_nothing_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The screen's « concluded » figure is summed from this declaration: none, no figure."""
    silent = replace(JEV_USAGES[JevUsage.MEMORY_PIN], concluded_outcomes=frozenset())
    monkeypatch.setattr(jev_registry, "JEV_USAGES", {**JEV_USAGES, JevUsage.MEMORY_PIN: silent})

    with pytest.raises(RuntimeError):
        assert_jev_registry_complete()


def test_every_concluded_outcome_is_a_word_its_usage_really_files() -> None:
    """A consumer renaming its outcome would leave the screen reading zero, in silence."""
    assert set(_SPELLED_IN) == set(JevUsage)
    unspelled = {
        usage.value: sorted(spec.concluded_outcomes - _words_spelled(_SPELLED_IN[usage]))
        for usage, spec in JEV_USAGES.items()
        if spec.concluded_outcomes - _words_spelled(_SPELLED_IN[usage])
    }

    assert not unspelled
    assert "never_an_outcome" not in _words_spelled(_SPELLED_IN[JevUsage.MEMORY_PIN])


def test_the_passage_reranking_ships_off_in_both_of_its_forms() -> None:
    """Observation first, application after the owner decides: neither runs by default."""
    for usage in (JevUsage.PASSAGE_RERANK_OBSERVATION, JevUsage.PASSAGE_RERANK):
        assert SETTING_SPECS[JEV_USAGES[usage].setting_key].default is False, usage.value


def test_the_passage_reranking_shares_one_slot_and_one_line_of_thresholds() -> None:
    observation = JEV_USAGES[JevUsage.PASSAGE_RERANK_OBSERVATION]
    application = JEV_USAGES[JevUsage.PASSAGE_RERANK]

    assert observation.llm_type == application.llm_type == "jev_passage_rerank"
    assert observation.thresholds_key != application.thresholds_key
    assert (observation.observes, application.observes) == (True, False)
    assert application.concluded_outcomes == {"reranked"}


def test_the_memory_selection_ships_off() -> None:
    """Switched on by the owner's decision alone: it does not run by default."""
    spec = JEV_USAGES[JevUsage.MEMORY_SELECTION]
    assert SETTING_SPECS[spec.setting_key].default is False


def test_the_memory_selection_applies_and_counts_what_it_did() -> None:
    """One usage, no observation before it (owner decision 2026-12-23): it is switched
    on directly, and what it did is read after the fact from the sums it declares."""
    spec = JEV_USAGES[JevUsage.MEMORY_SELECTION]

    assert spec.llm_type == "jev_memory_selection"
    assert (spec.observes, spec.observation_window) == (False, None)
    assert spec.concluded_outcomes == {"judged"}
    assert spec.tallies == ("added_facts", "passing_facts_recalled", "safety_alerts")
    assert not any(
        usage.value.startswith("memory_selection")
        for usage in JevUsage
        if usage is not JevUsage.MEMORY_SELECTION
    )


def test_a_declared_tally_is_a_short_plain_name() -> None:
    """A tally is a column value and a translation key: lowercase words, within the
    column's length, named once per usage."""
    for usage, spec in JEV_USAGES.items():
        assert len(set(spec.tallies)) == len(spec.tallies), usage.value
        for tally in spec.tallies:
            assert re.fullmatch(r"[a-z][a-z_]{2,39}", tally), (usage.value, tally)


def test_only_the_provisional_observations_declare_a_window() -> None:
    """« OK » on the screen after 7 days of observation, or once enough was observed:
    120 searches for the passages."""
    windows = {
        usage: spec.observation_window
        for usage, spec in JEV_USAGES.items()
        if spec.observation_window is not None
    }

    assert windows == {
        JevUsage.PASSAGE_RERANK_OBSERVATION: ObservationWindow(
            days=JEV_OBSERVATION_WINDOW_DAYS, operations=JEV_PASSAGE_RERANK_OBSERVED_SEARCHES
        ),
    }


def test_an_observing_usage_compares_every_answer_it_is_given() -> None:
    """A usage that only observes is worth its cost for one reason: its answers are held
    against what LIA decided — through its own gates, every one of them a compared one,
    or the screen would show a figure nothing fills."""
    observing = {usage for usage, spec in JEV_USAGES.items() if spec.observes}

    assert observing
    for usage in observing:
        assert JEV_USAGES[usage].concluded_outcomes == {"observed"}, usage.value
        gates = JEV_GATES[usage]
        assert gates and all(gate.compared for gate in gates), usage.value


def test_no_usage_observes_an_extractor_any_more() -> None:
    """The four extraction observers were retired on 2026-12-23 (ADR-325 amendment (b)):
    a usage that only watches another model work, with no gate of its own, is not
    declared again without a decision."""
    assert not [usage.value for usage in JevUsage if usage.value.startswith("observe_")]
    assert all(JEV_GATES[usage] for usage in JevUsage)


def test_the_engine_choice_concludes_on_every_verdict_it_can_give() -> None:
    """One vocabulary, the resolver's: the registry cannot import it, so it is held equal."""
    verdicts = {reason.value for reason in SHAPE_VERDICTS - {EngineReason.NO_DECISION}}

    assert JEV_USAGES[JevUsage.EXECUTION_MODE].concluded_outcomes == verdicts
