"""An answer that was not applied is compared with what the existing processing decided.

Which gates are compared is declared (``JevGate.compared``); which consumer compares each
is held here, so a gate declared compared that nothing compares — a figure the screen
would show at zero for ever — fails, and so does a comparison nobody declared.
"""

import ast
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from src.core.time_utils import now_utc
from src.domains.llm_config import jev_statistics_sink as sink_module
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer, compare_with_fallback
from src.domains.llm_config.jev_gates import JEV_GATES
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import JevStatisticsSink

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_CONSULTATION = "domains/agents/services/planner/jev_consultation.py"
#: The consumer that builds the unapplied answer of each compared gate.
_COMPARED_IN: dict[tuple[JevUsage, str], str] = {
    (
        JevUsage.MEMORY_REFERENCE_PRESENCE,
        "absence",
    ): "domains/agents/services/analysis/jev_memory_presence.py",
    (JevUsage.HITL_REJECTION, "rejection"): "domains/agents/services/hitl/jev_rejection.py",
    (JevUsage.HITL_EXCLUSION, "item"): "domains/agents/services/hitl/jev_item_filter.py",
    (JevUsage.MEETING_TEMPLATE, "template"): "domains/meetings/jev_selection.py",
    (JevUsage.RADIO_VERIFICATION, "line_margin"): "domains/radio/jev_checker.py",
    # One selector serves both: the usage is the one the request asked for.
    (JevUsage.CONSULTATION_PATH, "path"): _CONSULTATION,
    (JevUsage.CONSULTATION_BOUNDED, "path"): _CONSULTATION,
    (JevUsage.STORY_REPEAT, "repeat"): "domains/interests/story_repeat.py",
    (JevUsage.PASSAGE_RERANK_OBSERVATION, "useful"): "domains/rag_spaces/jev_rerank.py",
    **{
        (JevUsage.PSYCHE_APPRAISAL, key): "domains/agents/services/jev_psyche_appraisal.py"
        for key in ("valence", "energy", "initiative", "quality")
    },
}


@pytest.fixture
def sink() -> Iterator[JevStatisticsSink]:
    fresh = JevStatisticsSink()
    with patch.object(sink_module, "_SINK", fresh):
        yield fresh


def _unapplied_answers_built(source: str) -> list[set[str]]:
    """The string literals of each ``UnappliedAnswer(...)`` call a module's source holds."""
    return [
        {
            value.value
            for value in [*node.args, *(keyword.value for keyword in node.keywords)]
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
        }
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "UnappliedAnswer"
    ]


def test_the_same_decision_agrees_and_another_does_not(sink: JevStatisticsSink) -> None:
    usage, day = JevUsage.MEETING_TEMPLATE, now_utc().date()
    unapplied = UnappliedAnswer(usage, "template", 0.62, "user:quarterly")

    compare_with_fallback(unapplied, "user:quarterly")
    compare_with_fallback(unapplied, "builtin:minutes")

    assert sink.take().fallback == {
        (day, usage.value, "template", 62, True): 1,
        (day, usage.value, "template", 62, False): 1,
    }


def test_nothing_to_compare_files_nothing(sink: JevStatisticsSink) -> None:
    """JEV concluded, was off or failed: the existing decision stands alone."""
    compare_with_fallback(None, "user:quarterly")

    assert sink.pending_rows == 0


def test_what_is_declared_compared_is_what_a_consumer_compares() -> None:
    declared = {
        (usage, gate.key) for usage, gates in JEV_GATES.items() for gate in gates if gate.compared
    }

    assert declared == set(_COMPARED_IN)
    keys_by_module: dict[str, set[str]] = {}
    for (_usage, key), module in _COMPARED_IN.items():
        keys_by_module.setdefault(module, set()).add(key)
    for module, keys in keys_by_module.items():
        built = _unapplied_answers_built((_SRC / module).read_text(encoding="utf-8"))
        # Each answer names its gate key as a literal, never computed: this guard reads it.
        assert built and all(len(literals) == 1 for literals in built), module
        assert set().union(*built) == keys, module


def test_no_other_module_builds_an_unapplied_answer() -> None:
    """A comparison written for a gate that declares none would file nothing, in silence."""
    builders = set()
    for path in _SRC.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "UnappliedAnswer" in source and _unapplied_answers_built(source):
            builders.add(path.relative_to(_SRC).as_posix())

    assert builders == set(_COMPARED_IN.values())
