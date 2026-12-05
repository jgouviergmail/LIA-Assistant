"""The PromQL reader the dashboard guard stands on (``scripts/observability/promql.py``).

The guard judges what an expression READS — its series, matchers, groupings and
joins — where no Prometheus runs. A reader that misread one construct would
judge wrongly in silence, so each construct the dashboards and the rule files
use is pinned here. The whole corpus (1,282 expressions on 2026-12-03) was
compared, node for node, with Prometheus' own parser before these cases were
kept; the one it refused was a legacy alert Prometheus refuses too.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
READER_PATH = REPO_ROOT / "scripts" / "observability" / "promql.py"


def _load(name: str, path: Path) -> ModuleType:
    """Load a script by path, registered: its dataclasses resolve their own module."""
    if not path.exists():
        pytest.skip("guard needs the full repository checkout (scripts/observability/).")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def promql() -> ModuleType:
    return _load("promql", READER_PATH)


def test_a_selector_keeps_its_name_its_matchers_and_its_range(promql: ModuleType) -> None:
    source = 'rate(http_requests_total{endpoint=~"$endpoint", status!="200"}[$__rate_interval])'

    (selector,) = promql.selectors(promql.parse(source))

    assert selector.name == "http_requests_total"
    assert [(m.name, m.op, m.value) for m in selector.matchers] == [
        ("endpoint", "=~", "$endpoint"),
        ("status", "!=", "200"),
    ]
    assert selector.range == "$__rate_interval"
    assert source[slice(*selector.range_span)] == "$__rate_interval"
    assert source[selector.start : selector.end].startswith("http_requests_total{")


def test_a_name_matcher_is_the_selector_name(promql: ModuleType) -> None:
    (selector,) = promql.selectors(promql.parse('{__name__="up", job="lia-api"}'))

    assert (selector.name, [m.name for m in selector.matchers]) == ("up", ["job"])


@pytest.mark.parametrize(
    ("source", "grouping", "without"),
    [
        ("sum by (model, le) (rate(x_bucket[5m]))", ("model", "le"), False),
        ("sum(rate(x_bucket[5m])) by (le)", ("le",), False),
        ("sum without (instance) (x)", ("instance",), True),
        ("sum(rate(x_total[5m]))", (), False),
    ],
)
def test_an_aggregation_reads_its_clause_before_or_after_its_operand(
    promql: ModuleType, source: str, grouping: tuple[str, ...], without: bool
) -> None:
    node = promql.parse(source)

    assert isinstance(node, promql.Aggregation)
    assert (node.op, node.grouping, node.without) == ("sum", grouping, without)


def test_a_parametrised_aggregation_keeps_its_parameter_apart(promql: ModuleType) -> None:
    node = promql.parse("topk(10, sum by (endpoint) (rate(http_requests_total[1h])))")

    assert isinstance(node, promql.Aggregation) and node.op == "topk"
    assert isinstance(node.param, promql.Number) and node.param.text == "10"
    assert isinstance(node.expr, promql.Aggregation) and node.expr.grouping == ("endpoint",)


def test_operators_bind_as_prometheus_binds_them(promql: ModuleType) -> None:
    node = promql.parse("a + b * c or d")

    assert (node.op, node.lhs.op, node.lhs.rhs.op) == ("or", "+", "*")
    assert promql.parse("2 ^ 3 ^ 2").rhs.op == "^", "`^` groups from the right"


def test_a_matching_clause_is_read_with_its_side_and_its_labels(promql: ModuleType) -> None:
    node = promql.parse("a / on (endpoint) group_left (method) b")

    assert (node.matching, node.matching_labels, node.group, node.include) == (
        "on",
        ("endpoint",),
        "left",
        ("method",),
    )
    assert promql.parse("a > bool 0").return_bool
    assert promql.parse("a or on() vector(0)").matching == "on"
    assert promql.parse("a or vector(0)").matching is None


def test_the_operator_position_allows_an_exact_rewrite(promql: ModuleType) -> None:
    source = "sum by (kind) (increase(x_total[1h])) or vector(0)"
    node = promql.parse(source)

    assert source[slice(*node.op_span)] == "or"
    rewritten = source[: node.op_span[1]] + " on()" + source[node.op_span[1] :]
    assert rewritten == "sum by (kind) (increase(x_total[1h])) or on() vector(0)"


def test_a_range_on_an_expression_is_a_subquery_and_modifiers_are_skipped(
    promql: ModuleType,
) -> None:
    node = promql.parse("max_over_time(rate(x_total[5m])[1h:5m])")

    (subquery,) = [n for n in promql.walk(node) if isinstance(n, promql.Subquery)]
    assert (subquery.range, subquery.step) == ("1h", "5m")
    (selector,) = promql.selectors(promql.parse("x_total offset 1h @ 1700000000"))
    assert (selector.name, selector.offset) == ("x_total", "1h")


def test_comments_strings_and_recording_rule_names_are_read(promql: ModuleType) -> None:
    source = 'api:latency:p95_5m{endpoint="a # not a comment"}  # a comment naming ghost_total'

    (selector,) = promql.selectors(promql.parse(source))

    assert selector.name == "api:latency:p95_5m"
    assert selector.matchers[0].value == "a # not a comment"


@pytest.mark.parametrize(
    "source",
    [
        "sum(rate(http_requests_total[5m])",
        "rate(x_total[5m]) > 0.00 2",
        'x_total{status~"5.."}',
        "sum by (a) rate(x[5m])",
        "",
    ],
)
def test_what_is_not_promql_is_refused(promql: ModuleType, source: str) -> None:
    with pytest.raises(promql.PromQLError):
        promql.parse(source)
