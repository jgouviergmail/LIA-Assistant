#!/usr/bin/env python3
"""What a PromQL expression returns, read without a Prometheus.

A panel is wrong in ways no syntax check sees: a matcher on a label the series
does not carry returns nothing for ever, a ``by (x)`` over a metric with no
``x`` draws one unnamed line, two sides of a division grouped differently never
pair, a counter read without ``rate()`` shows the life of a process. Each of
those needs the label set of every operand — which is known: the code declares
its metrics with their labels (``measure_metric_coverage.metric_definitions``),
a recording rule is an expression, and ``prometheus.yml`` says what a scrape
adds.

``SeriesCatalogue`` holds those facts; ``infer`` walks an expression and returns
its result's label set, reporting what cannot hold. A series of an exporter
(``node_*``, ``container_*``…) carries labels nothing here declares: its label
set is unknown, and an unknown set is never judged.

Standard library plus PyYAML.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PROM_DIR = REPO_ROOT / "infrastructure" / "observability" / "prometheus"
#: The scrape job that reads the API's own metrics.
API_JOB = "lia-api"
#: Gauge modes that expose one series per worker process, each under a ``pid`` label.
PER_WORKER_MODES = frozenset({None, "all", "liveall"})
COUNTER_FUNCTIONS = frozenset({"rate", "increase", "irate", "resets", "changes"})
#: Reading a counter through these counts its events.
EVENT_FUNCTIONS = frozenset({"rate", "increase", "irate"})
#: Functions over a range that return one sample per series.
RANGE_FUNCTIONS = COUNTER_FUNCTIONS | frozenset(
    {
        "avg_over_time", "max_over_time", "min_over_time", "sum_over_time", "count_over_time",
        "last_over_time", "quantile_over_time", "stddev_over_time", "stdvar_over_time",
        "present_over_time", "absent_over_time", "delta", "idelta", "deriv", "predict_linear",
        "mad_over_time",
    }
)  # fmt: skip
#: Reading a counter through these says nothing false about it.
COUNTER_SAFE_OVER_TIME = frozenset({"present_over_time", "absent_over_time", "count_over_time"})
CUMULATIVE = frozenset({"counter", "histogram_bucket", "histogram_count", "histogram_sum"})
_DURATION = re.compile(r"(\d+)(ms|[smhdwy])")
_UNIT_SECONDS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000}


def load_script(name: str, path: Path) -> ModuleType:
    """Load a sibling script by path, registered so that its dataclasses resolve."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


promql = load_script("promql", Path(__file__).with_name("promql.py"))
measurer = load_script(
    "measure_metric_coverage", REPO_ROOT / "scripts" / "audit" / "measure_metric_coverage.py"
)


def duration_seconds(text: str) -> float | None:
    """Seconds of a literal duration (``5m``, ``1h30m``); None for a Grafana macro."""
    parts = _DURATION.findall(text)
    if not parts or "".join(number + unit for number, unit in parts) != text:
        return None
    return sum(int(number) * _UNIT_SECONDS[unit] for number, unit in parts)


@dataclass(frozen=True)
class SeriesInfo:
    """What is known of one series name.

    Attributes:
        kind: ``counter``, ``gauge``, ``histogram_bucket``, ``histogram_count``,
            ``histogram_sum``, ``rule`` or ``external``.
        labels: Its label names; None when nothing declares them.
        metric: The code metric it belongs to, None for a rule or an exporter's series.
        scrape_seconds: How often its job is scraped.
        window_seconds: For a rule, the shortest range its expression reads; None
            when it reads none.
    """

    kind: str
    labels: frozenset[str] | None
    metric: str | None = None
    scrape_seconds: float = 30.0
    window_seconds: float | None = None


@dataclass(frozen=True)
class Inferred:
    """The result of an expression.

    Attributes:
        kind: ``scalar``, ``string`` or ``vector``.
        labels: The label names of a vector; None when unknown.
        bare: The selector this result still is, untouched by any function,
            aggregation or operator — the state a raw counter is caught in.
        constant: True for ``vector(<number>)``.
    """

    kind: str
    labels: frozenset[str] | None = None
    bare: Any = None
    constant: bool = False


Report = Callable[[str, str], None]


class SeriesCatalogue:
    """The series this repository can name: code metrics, recording rules, exporters."""

    def __init__(
        self,
        definitions: dict[str, Any] | None = None,
        rules: dict[str, dict[str, Any]] | None = None,
        scrape: dict[str, Any] | None = None,
    ) -> None:
        self.definitions = definitions if definitions is not None else measurer.metric_definitions()
        self.rules = rules if rules is not None else _loaded_recording_rules()
        config = scrape if scrape is not None else _scrape_config()
        self._global_interval = (
            duration_seconds(str((config.get("global") or {}).get("scrape_interval", "30s")))
            or 30.0
        )
        self._jobs = {job["job_name"]: job for job in config.get("scrape_configs") or []}
        self._by_series: dict[str, tuple[Any, str]] = {}
        for definition in self.definitions.values():
            for series in definition.series:
                self._by_series[series] = (definition, _series_kind(definition, series))
        self._rule_cache: dict[str, SeriesInfo] = {}

    def _job_interval(self, job: str) -> float:
        interval = (self._jobs.get(job) or {}).get("scrape_interval")
        return (
            duration_seconds(str(interval)) or self._global_interval
            if interval
            else self._global_interval
        )

    def _scrape_labels(self, job: str, series: str) -> set[str]:
        """Labels a scrape of ``job`` adds to ``series``: target labels and relabelling."""
        config = self._jobs.get(job) or {}
        added = {"job", "instance"}
        for target in config.get("static_configs") or []:
            added.update((target.get("labels") or {}).keys())
        for rule in config.get("metric_relabel_configs") or []:
            target_label = rule.get("target_label")
            if (
                target_label
                and rule.get("source_labels") == ["__name__"]
                and re.fullmatch(str(rule.get("regex", "(.*)")), series)
            ):
                added.add(target_label)
        return added

    def info(self, series: str) -> SeriesInfo:
        """What is known of ``series``; an unknown name is an exporter's, labels unknown."""
        if series in self._by_series:
            definition, kind = self._by_series[series]
            labels: frozenset[str] | None = None
            if definition.labels is not None:
                own = set(definition.labels) | self._scrape_labels(API_JOB, series)
                if kind == "histogram_bucket":
                    own.add("le")
                if kind == "gauge" and definition.multiprocess_mode in PER_WORKER_MODES:
                    own.add("pid")
                labels = frozenset(own)
            return SeriesInfo(kind, labels, definition.name, self._job_interval(API_JOB))
        if series in self.rules:
            return self._rule(series)
        for prefix, producer in measurer.EXTERNAL_PRODUCERS.items():
            if series.startswith(prefix) and producer.startswith("job:"):
                return SeriesInfo(
                    _external_kind(series), None, None, self._job_interval(producer[4:])
                )
        return SeriesInfo(_external_kind(series), None, None, self._global_interval)

    def _rule(self, name: str) -> SeriesInfo:
        if name not in self._rule_cache:
            # A rule reading itself would recurse for ever: it is unknown until read.
            self._rule_cache[name] = SeriesInfo("rule", None)
            rule = self.rules[name]
            tree = promql.parse(str(rule["expr"]))
            result = infer(tree, self, lambda code, message: None)
            labels = (
                frozenset(result.labels | set(rule.get("labels") or {}))
                if result.labels is not None
                else None
            )
            self._rule_cache[name] = SeriesInfo(
                "rule", labels, None, self._global_interval, self._shortest_window(tree)
            )
        return self._rule_cache[name]

    def _shortest_window(self, tree: Any) -> float | None:
        windows: list[float] = []
        for node in promql.walk(tree):
            if isinstance(node, promql.Selector):
                if node.range is not None:
                    seconds = duration_seconds(node.range)
                    if seconds is not None:
                        windows.append(seconds)
                elif node.name in self.rules:
                    inner = self._rule(node.name).window_seconds
                    if inner is not None:
                        windows.append(inner)
            elif isinstance(node, promql.Subquery):
                seconds = duration_seconds(node.range)
                if seconds is not None:
                    windows.append(seconds)
        return min(windows) if windows else None


def _series_kind(definition: Any, series: str) -> str:
    if definition.kind == "Counter":
        return "counter"
    if definition.kind == "Histogram":
        return "histogram_" + series.rsplit("_", 1)[1]
    return "gauge"


def _external_kind(series: str) -> str:
    """An exporter's series is cumulative when its name says so; its labels stay unknown."""
    for suffix, kind in (
        ("_bucket", "histogram_bucket"),
        ("_count", "histogram_count"),
        ("_sum", "histogram_sum"),
        ("_total", "counter"),
    ):
        if series.endswith(suffix):
            return kind
    return "external"


def _scrape_config() -> dict[str, Any]:
    return yaml.safe_load((PROM_DIR / "prometheus.yml").read_text(encoding="utf-8")) or {}


def _loaded_recording_rules() -> dict[str, dict[str, Any]]:
    """``{record: rule}`` of the rule files ``prometheus.yml`` loads."""
    found: dict[str, dict[str, Any]] = {}
    for path in measurer.coverage_rule_files():
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for group in doc.get("groups") or []:
            for rule in group.get("rules") or []:
                if "record" in rule:
                    found[rule["record"]] = rule
    return found


# ------------------------------------------------------------------------ inference


def _target_free(labels: frozenset[str]) -> list[str]:
    """Labels worth naming in a message: the scrape's own are noise there."""
    return sorted(labels - {"job", "instance", "service", "app", "metric_type"})


def _equality_labels(selector: Any) -> frozenset[str]:
    return frozenset(m.name for m in selector.matchers if m.op == "=")


def _matches_empty(matcher: Any) -> bool:
    """True when the matcher is satisfied by a series that lacks the label."""
    if matcher.op in ("=", "!="):
        return (matcher.value == "") == (matcher.op == "=")
    if "$" in matcher.value or "[[" in matcher.value:
        # A Grafana variable: "All" interpolates to a pattern that matches the empty value.
        return matcher.op == "=~"
    try:
        hit = re.fullmatch(matcher.value, "") is not None
    except re.error:
        return True
    return hit == (matcher.op == "=~")


def infer(node: Any, catalogue: SeriesCatalogue, report: Report) -> Inferred:
    """The result of ``node``, reporting what cannot hold.

    Args:
        node: A parsed expression.
        catalogue: The series the tree can name.
        report: Called with ``(code, message)`` for each defect found.

    Returns:
        What the expression returns.
    """
    if isinstance(node, promql.Number):
        return Inferred("scalar")
    if isinstance(node, promql.String):
        return Inferred("string")
    if isinstance(node, promql.Paren):
        return infer(node.expr, catalogue, report)
    if isinstance(node, promql.Unary):
        inner = infer(node.expr, catalogue, report)
        return Inferred(inner.kind, inner.labels)
    if isinstance(node, promql.Subquery):
        inner = infer(node.expr, catalogue, report)
        return Inferred(inner.kind, inner.labels)
    if isinstance(node, promql.Selector):
        return _selector(node, catalogue, report)
    if isinstance(node, promql.Call):
        return _call(node, catalogue, report)
    if isinstance(node, promql.Aggregation):
        return _aggregation(node, catalogue, report)
    if isinstance(node, promql.Binary):
        return _binary(node, catalogue, report)
    raise TypeError(f"unknown node {type(node).__name__}")  # pragma: no cover - defensive


def _selector(node: Any, catalogue: SeriesCatalogue, report: Report) -> Inferred:
    if node.name is None:
        return Inferred("vector", None, bare=node)
    info = catalogue.info(node.name)
    if info.labels is not None:
        for matcher in node.matchers:
            if matcher.name in info.labels or _matches_empty(matcher):
                continue
            report(
                "unknown-label-matcher",
                f'{node.name}{{{matcher.name}{matcher.op}"{matcher.value}"}} matches nothing: '
                f"the series carries {_target_free(info.labels) or 'no label of its own'}",
            )
    return Inferred("vector", info.labels, bare=node)


def _raw(result: Inferred, catalogue: SeriesCatalogue, report: Report, where: str) -> None:
    """Report a cumulative series reaching ``where`` untouched."""
    selector = result.bare
    if selector is None or selector.name is None or selector.range is not None:
        return
    kind = catalogue.info(selector.name).kind
    if kind in CUMULATIVE:
        report(
            "raw-counter",
            f"{selector.name} is a {kind.replace('_', ' ')} read {where} without rate() or "
            "increase(): the figure is the life of a process and falls to zero at each restart",
        )


def _call(node: Any, catalogue: SeriesCatalogue, report: Report) -> Inferred:
    function = node.func
    results = [infer(arg, catalogue, report) for arg in node.args]
    if function == "vector":
        return Inferred("vector", frozenset(), constant=True)
    if function in ("scalar", "time", "pi"):
        for result in results:
            _raw(result, catalogue, report, f"by {function}()")
        return Inferred("scalar")
    vectors = [result for result in results if result.kind == "vector"]
    if not vectors:
        # hour(), day_of_week()… with no argument return one unlabelled sample.
        return Inferred("vector", frozenset()) if not node.args else Inferred("scalar")
    operand = vectors[0]
    selector = operand.bare
    if function in RANGE_FUNCTIONS:
        if selector is not None and selector.name is not None:
            kind = catalogue.info(selector.name).kind
            if function in COUNTER_FUNCTIONS and kind == "gauge":
                report(
                    "rate-on-gauge",
                    f"{function}({selector.name}): a gauge goes up and down, {function}() "
                    "reads every fall as a counter reset",
                )
            if (
                function not in COUNTER_FUNCTIONS
                and function not in COUNTER_SAFE_OVER_TIME
                and kind in CUMULATIVE
            ):
                report(
                    "raw-counter",
                    f"{function}({selector.name}): {selector.name} is cumulative, its average or "
                    "maximum over time is the life of a process",
                )
        if function in ("absent_over_time",) and selector is not None:
            return Inferred("vector", _equality_labels(selector))
        return Inferred("vector", operand.labels)
    if function == "absent":
        return Inferred(
            "vector", _equality_labels(selector) if selector is not None else frozenset()
        )
    if function == "histogram_quantile":
        _raw(operand, catalogue, report, "by histogram_quantile()")
        if operand.labels is not None and "le" not in operand.labels:
            report(
                "quantile-without-le",
                "histogram_quantile() over a vector with no `le` label returns NaN: "
                "keep `le` in the aggregation under it",
            )
        return Inferred("vector", operand.labels - {"le"} if operand.labels is not None else None)
    if function in ("label_replace", "label_join"):
        _raw(operand, catalogue, report, f"by {function}()")
        added = (
            node.args[1].value
            if len(node.args) > 1 and isinstance(node.args[1], promql.String)
            else None
        )
        labels = (
            operand.labels | {added} if operand.labels is not None and added else operand.labels
        )
        return Inferred("vector", labels)
    _raw(operand, catalogue, report, f"by {function}()")
    return Inferred("vector", operand.labels)


def _aggregation(node: Any, catalogue: SeriesCatalogue, report: Report) -> Inferred:
    operand = infer(node.expr, catalogue, report)
    if node.param is not None:
        infer(node.param, catalogue, report)
    if node.op not in ("count", "group"):
        _raw(operand, catalogue, report, f"by {node.op}()")
    grouping = frozenset(node.grouping)
    if operand.labels is not None and not node.without:
        absent = sorted(grouping - operand.labels)
        if absent:
            report(
                "unknown-label-grouping",
                f"{node.op} by ({', '.join(node.grouping)}): {absent} not on the operand, "
                f"which carries {_target_free(operand.labels) or 'no label of its own'}",
            )
    if node.op in ("topk", "bottomk", "limitk", "limit_ratio"):
        return Inferred("vector", operand.labels)
    if node.op == "count_values":
        added = node.param.value if isinstance(node.param, promql.String) else None
        base = (
            (operand.labels - grouping if operand.labels is not None else None)
            if node.without
            else grouping
        )
        return Inferred("vector", base | {added} if base is not None and added else base)
    if node.without:
        return Inferred("vector", operand.labels - grouping if operand.labels is not None else None)
    return Inferred("vector", grouping)


def is_bare_zero_fallback(node: Any) -> bool:
    """True for ``A or vector(<number>)`` written with no ``on()``."""
    if not (isinstance(node, promql.Binary) and node.op == "or" and node.matching is None):
        return False
    fallback = node.rhs
    while isinstance(fallback, promql.Paren):
        fallback = fallback.expr
    return isinstance(fallback, promql.Call) and fallback.func == "vector"


def _unwrapped(node: Any) -> Any:
    while isinstance(node, promql.Paren):
        node = node.expr
    return node


def zero_fallback(node: Any) -> Any | None:
    """The ``A or [on()] vector(<number>)`` an expression ends on, parentheses aside."""
    node = _unwrapped(node)
    if isinstance(node, promql.Binary) and node.op == "or":
        fallback = _unwrapped(node.rhs)
        if isinstance(fallback, promql.Call) and fallback.func == "vector":
            return node
    return None


def reading(node: Any) -> str | None:
    """What an expression measures, as far as its shape says.

    * ``events``: a count of events and nothing else — every series is read through
      ``increase()`` or ``rate()``, scaled by a number at most. No series is no event.
    * ``quantile``: a ``histogram_quantile``. Nothing observed is no value, never zero.
    * ``ratio``: one vector divided by another. An empty denominator is no value either.
    * None: a state, a comparison, several vectors added — its absence says nothing.

    Args:
        node: The expression; a zero fallback it ends on is set aside.

    Returns:
        The reading, or None.
    """
    fallback = zero_fallback(node)
    body = fallback.lhs if fallback is not None else node
    nodes = list(promql.walk(body))
    if any(
        isinstance(inner, promql.Call) and inner.func == "histogram_quantile" for inner in nodes
    ):
        return "quantile"
    binaries = [inner for inner in nodes if isinstance(inner, promql.Binary)]
    between_vectors = [
        inner for inner in binaries if promql.selectors(inner.lhs) and promql.selectors(inner.rhs)
    ]
    if any(inner.op == "/" for inner in between_vectors):
        return "ratio"
    if between_vectors or any(inner.op not in ("*", "/") for inner in binaries):
        return None
    counted = {
        id(argument)
        for inner in nodes
        if isinstance(inner, promql.Call) and inner.func in EVENT_FUNCTIONS
        for argument in inner.args
    }
    selectors = promql.selectors(body)
    if selectors and all(id(selector) in counted for selector in selectors):
        return "events"
    return None


def _children(node: Any) -> list[Any]:
    if isinstance(node, promql.Binary):
        return [node.lhs, node.rhs]
    if isinstance(node, promql.Call):
        return list(node.args)
    if isinstance(node, promql.Aggregation):
        return [node.expr] if node.param is None else [node.param, node.expr]
    if isinstance(node, promql.Unary | promql.Paren | promql.Subquery):
        return [node.expr]
    return []


def _is_zero(node: Any) -> bool:
    node = _unwrapped(node)
    if not isinstance(node, promql.Number):
        return False
    try:
        return float(node.text) == 0.0
    except ValueError:
        return False


def _kept_when_positive(node: Any) -> set[int]:
    """The selectors a ``> 0`` (or ``!= 0``) filter keeps only once they hold a value."""
    kept: set[int] = set()
    for inner in promql.walk(node):
        if (
            isinstance(inner, promql.Binary)
            and inner.op in (">", "!=")
            and not inner.return_bool
            and _is_zero(inner.rhs)
        ):
            kept.update(id(selector) for selector in promql.selectors(inner.lhs))
    return kept


def _zeroes_its_product(node: Any) -> bool:
    return any(
        isinstance(inner, promql.Binary) and inner.return_bool for inner in promql.walk(node)
    )


def ages_of_an_unwritten_stamp(node: Any, catalogue: SeriesCatalogue) -> list[str]:
    """Application gauges whose age is shown although nothing may have written them yet.

    ``time() - stamp``: a gauge the code declares reads zero from its declaration to its
    first write, and the difference is then the age of the epoch, drawn as a duration.
    Three panels showed "56 years" between a start and the first run of their job
    (2026-12-03). The stamp is filtered (``stamp > 0``), so the panel says it has no
    value; or the difference is multiplied by a ``bool`` comparison that zeroes it.

    An exporter's stamp is not judged: nothing here says what it holds before a write.

    Args:
        node: The expression.
        catalogue: The series this repository can name.

    Returns:
        The sorted names of the stamps read with no such guard.
    """
    found: set[str] = set()

    def visit(current: Any, zeroed: bool) -> None:
        if isinstance(current, promql.Binary):
            if current.op == "*" and (
                _zeroes_its_product(current.lhs) or _zeroes_its_product(current.rhs)
            ):
                zeroed = True
            head = _unwrapped(current.lhs)
            if (
                current.op == "-"
                and not zeroed
                and isinstance(head, promql.Call)
                and head.func == "time"
            ):
                kept = _kept_when_positive(current.rhs)
                for selector in promql.selectors(current.rhs):
                    if (
                        selector.name is not None
                        and id(selector) not in kept
                        and catalogue.info(selector.name).kind == "gauge"
                    ):
                        found.add(selector.name)
        for child in _children(current):
            visit(child, zeroed)

    visit(node, False)
    return sorted(found)


def reads_milliseconds(node: Any) -> bool:
    """True for ``<expression> * 1000``: seconds turned into what a date unit reads."""
    node = _unwrapped(node)
    if not (isinstance(node, promql.Binary) and node.op == "*"):
        return False
    for side in (node.lhs, node.rhs):
        side = _unwrapped(side)
        if isinstance(side, promql.Number):
            try:
                if float(side.text) == 1000.0:
                    return True
            except ValueError:
                continue
    return False


def scales_a_rate_to_a_longer_period(node: Any) -> bool:
    """True when an expression multiplies by 60, 3600 or 86400: a rate per minute, hour or day."""
    for inner in promql.walk(node):
        if not (isinstance(inner, promql.Binary) and inner.op == "*"):
            continue
        for side in (inner.lhs, inner.rhs):
            side = _unwrapped(side)
            if isinstance(side, promql.Number):
                try:
                    if float(side.text) in (60.0, 3600.0, 86400.0):
                        return True
                except ValueError:
                    continue
    return False


def _is_delta_of_itself(node: Any) -> bool:
    """True for ``x - x offset <d>``: an exact count between two samples.

    ``increase()`` extrapolates to the edges of its window (three events read
    3.05 over an hour sampled every minute); the difference of a counter with
    its own past does not. It is a deliberate reading of a counter, not a raw one.
    """
    lhs, rhs = node.lhs, node.rhs
    return (
        node.op == "-"
        and isinstance(lhs, promql.Selector)
        and isinstance(rhs, promql.Selector)
        and lhs.name == rhs.name
        and lhs.matchers == rhs.matchers
        and lhs.range is None
        and rhs.range is None
        and rhs.offset is not None
        and lhs.offset is None
    )


def _binary(node: Any, catalogue: SeriesCatalogue, report: Report) -> Inferred:
    lhs = infer(node.lhs, catalogue, report)
    rhs = infer(node.rhs, catalogue, report)
    if _is_delta_of_itself(node):
        return Inferred("vector", lhs.labels)
    for side in (lhs, rhs):
        _raw(side, catalogue, report, f"in `{node.op}`")
    if lhs.kind != "vector" and rhs.kind != "vector":
        return Inferred("scalar")
    if lhs.kind != "vector":
        return Inferred("vector", rhs.labels)
    if rhs.kind != "vector":
        return Inferred("vector", lhs.labels)
    if node.op in ("and", "unless"):
        return Inferred("vector", lhs.labels)
    if node.op == "or":
        if is_bare_zero_fallback(node):
            report(
                "zero-fallback",
                "`... or vector(0)` adds an unnamed series at zero beside any labelled result: "
                "write `or on() vector(0)`, which adds it only when nothing else is there",
            )
        if lhs.labels is None or rhs.labels is None:
            return Inferred("vector", None)
        # Either side's series may be returned: a label of either may be on a result.
        return Inferred("vector", lhs.labels | rhs.labels)
    if lhs.labels is None or rhs.labels is None:
        return Inferred("vector", None)
    matching = frozenset(node.matching_labels)
    include = frozenset(node.include)
    # A comparison with no `bool` filters: what passes is the left sample, every label kept.
    filters = node.op in promql.COMPARISONS and not node.return_bool
    if node.matching == "on":
        if node.group == "left":
            return Inferred("vector", lhs.labels | include)
        if node.group == "right":
            return Inferred("vector", rhs.labels | include)
        return Inferred("vector", lhs.labels if filters else matching)
    if node.matching == "ignoring":
        if node.group == "left":
            return Inferred("vector", lhs.labels | include)
        if node.group == "right":
            return Inferred("vector", rhs.labels | include)
        if lhs.labels - matching != rhs.labels - matching and not (lhs.constant or rhs.constant):
            report(
                "vector-matching",
                f"`{node.op} ignoring({', '.join(sorted(matching))})`: left carries "
                f"{sorted(lhs.labels - matching)}, right {sorted(rhs.labels - matching)} — no pair "
                "matches, the result is empty",
            )
        return Inferred("vector", lhs.labels if filters else lhs.labels - matching)
    if lhs.labels != rhs.labels:
        report(
            "vector-matching",
            f"`{node.op}` with no on()/ignoring(): left carries {sorted(lhs.labels)}, right "
            f"{sorted(rhs.labels)} — no pair matches, the result is empty",
        )
    return Inferred("vector", lhs.labels)
