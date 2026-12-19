"""The JEV registry declares the usages that remain, each with its own switch and slot."""

import ast
import re
from dataclasses import replace
from pathlib import Path

import pytest

from src.domains.agents.services.engine_resolution import SHAPE_VERDICTS, EngineReason
from src.domains.llm_config import jev_registry
from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY
from src.domains.llm_config.jev_gates import JEV_GATES, OBSERVER_USAGES
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage, assert_jev_registry_complete
from src.domains.system_settings.models import SystemSettingKey
from src.domains.system_settings.registry import SETTING_SPECS
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_PREVIEW_KINDS = ("email", "event", "task", "file", "reminder", "ticket", "mcp", "document")
_SRC = Path(__file__).resolve().parents[4] / "src"
_OBSERVER = "domains/agents/services/jev_extraction_observer.py"
_CONSULTATION = "domains/agents/services/planner/jev_consultation.py"
_CLASSIFICATION = "domains/agents/services/qualification/service.py"
#: Where each usage's outcome words are spelled: the module that counts them, or the one
#: whose vocabulary it files (the engine's reasons, the runtime's own « success »).
_SPELLED_IN: dict[JevUsage, str] = {
    JevUsage.MEETING_TEMPLATE: "infrastructure/llm/jev_runtime.py",
    JevUsage.RADIO_VERIFICATION: "domains/radio/jev_checker.py",
    JevUsage.CONSULTATION_PATH: _CONSULTATION,
    JevUsage.CONSULTATION_BOUNDED: _CONSULTATION,
    JevUsage.OBSERVE_MEMORY: _OBSERVER,
    JevUsage.OBSERVE_INTERESTS: _OBSERVER,
    JevUsage.OBSERVE_JOURNAL: _OBSERVER,
    JevUsage.OBSERVE_OPEN_LOOPS: _OBSERVER,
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


def test_an_observing_usage_compares_every_answer_it_is_given() -> None:
    """A usage that only observes is worth its cost for one reason: its answers are held
    against what LIA decided. Through its extractor's proposal, or through its own gates —
    then every gate is a compared one, or the screen would show a figure nothing fills."""
    observing = {usage for usage, spec in JEV_USAGES.items() if spec.observes}

    assert observing >= OBSERVER_USAGES
    for usage in observing:
        assert JEV_USAGES[usage].concluded_outcomes == {"observed"}, usage.value
        gates = JEV_GATES.get(usage, ())
        assert bool(gates) is (usage not in OBSERVER_USAGES), usage.value
        assert all(gate.compared for gate in gates), usage.value


def test_the_engine_choice_concludes_on_every_verdict_it_can_give() -> None:
    """One vocabulary, the resolver's: the registry cannot import it, so it is held equal."""
    verdicts = {reason.value for reason in SHAPE_VERDICTS - {EngineReason.NO_DECISION}}

    assert JEV_USAGES[JevUsage.EXECUTION_MODE].concluded_outcomes == verdicts
