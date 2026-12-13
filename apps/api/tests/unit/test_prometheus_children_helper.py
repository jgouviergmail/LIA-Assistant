"""A test that clears the Prometheus registry gives it back as it found it.

Six modules assert exact counter values and start each test with no series left by an
earlier one. They used to clear the children of EVERY collector of the global registry
and never restore them: the series the application exports at zero when it is imported
(``export_at_zero``, ADR-119) were gone for every later test of the same worker, which
then read a registry no boot would produce. Measured 2026-12-10: the five cases of
``test_event_location_contract.py`` and one of ``test_plan_link_check.py`` failed on
« the alerted series must exist from boot » whenever a clearing module ran first.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from src.infrastructure.observability.metrics_semantic_links import semantic_link_refusals_total
from tests.helpers.prometheus_children import cleared_prometheus_children

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parents[1]


def _runtime_refusals() -> float | None:
    return REGISTRY.get_sample_value("semantic_link_refusals_total", {"door": "runtime"})


class TestTheRegistryIsHandedBack:
    def test_no_series_is_left_inside_and_every_series_is_back_afterwards(self) -> None:
        # The series exists as a boot exports it, with whatever this worker counted so far.
        semantic_link_refusals_total.labels(door="runtime")
        before = _runtime_refusals()
        assert before is not None

        with cleared_prometheus_children():
            assert _runtime_refusals() is None
            semantic_link_refusals_total.labels(door="runtime").inc()
            assert _runtime_refusals() == 1.0

        assert _runtime_refusals() == before

    def test_it_is_handed_back_when_the_test_fails_too(self) -> None:
        semantic_link_refusals_total.labels(door="runtime")
        before = _runtime_refusals()

        with pytest.raises(RuntimeError), cleared_prometheus_children():
            raise RuntimeError("a failing test")

        assert _runtime_refusals() == before


def _clears_children_itself(source: str) -> bool:
    """Whether a module clears a collector's children by hand (``._metrics.clear()``)."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "clear"
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_metrics"
        for node in ast.walk(ast.parse(source))
    )


class TestNoTestClearsTheRegistryForGood:
    def test_the_reader_tells_a_clearing_call_from_a_mention(self) -> None:
        assert _clears_children_itself("collector._metrics.clear()\n")
        assert not _clears_children_itself("# collector._metrics.clear()\nservice._metrics = 1\n")

    def test_every_test_module_goes_through_the_helper(self) -> None:
        helper = TESTS / "helpers" / "prometheus_children.py"
        offenders = sorted(
            path.relative_to(TESTS).as_posix()
            for path in TESTS.rglob("*.py")
            if path != helper and _clears_children_itself(path.read_text(encoding="utf-8"))
        )
        assert not offenders, (
            f"test module(s) clearing every Prometheus series for good: {offenders} — use "
            "tests.helpers.prometheus_children.cleared_prometheus_children, which gives the "
            "registry back when the test ends"
        )
