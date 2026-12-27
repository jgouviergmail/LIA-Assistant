#!/usr/bin/env python3
"""Which Prometheus metrics defined in code are wired into observability.

A metric nobody can see is a metric nobody acts on: ADR-148 shipped
``heartbeat_source_dropped_total`` precisely because a source that failed open
left no trace, and the defect went unnoticed for a week. This script measures
the inverse risk — a metric that EXISTS but reaches no dashboard, recording
rule or alert.

"Covered" means the metric name is referenced by at least one of:
  - a Grafana dashboard panel expression (rows walked recursively),
  - a Prometheus recording rule,
  - a Prometheus alerting rule.

Histograms/summaries are matched on their exposed suffixes too
(``_bucket`` / ``_count`` / ``_sum``), because a dashboard legitimately charts
``foo_bucket`` while the code defines ``foo``.

Usage (from any directory):
    python scripts/audit/measure_metric_coverage.py            # report
    python scripts/audit/measure_metric_coverage.py --json     # machine-readable
    python scripts/audit/measure_metric_coverage.py --update   # shrink the ratchet baseline
    python scripts/audit/measure_metric_coverage.py --producers  # every series read has a producer

Paths resolve from this file's location, so the script is CWD-independent
(F023 — the same trap that made the audit scripts fail from the repo root).
Standard library plus PyYAML, and the dashboard walker reused from
``scripts/observability/validate_observability.py`` (single source of truth for
how a Grafana row nests its children).
"""

from __future__ import annotations

import ast
import functools
import importlib.util
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "apps" / "api" / "src"
PROM_DIR = REPO_ROOT / "infrastructure" / "observability" / "prometheus"
BASELINE_PATH = REPO_ROOT / "apps" / "api" / "tests" / "unit" / "metric_coverage_baseline.json"

#: prometheus_client constructors whose first positional argument is the metric name.
METRIC_FACTORIES = frozenset({"Counter", "Gauge", "Histogram", "Summary", "Info", "Enum"})

#: Suffixes Prometheus exposes for histogram/summary families.
EXPOSED_SUFFIXES = ("", "_bucket", "_count", "_sum")

#: The ways a gauge is written. A use that is none of them cannot be named by the walk.
GAUGE_METHODS = frozenset(
    {"set", "inc", "dec", "set_to_current_time", "set_function", "track_inprogress"}
)

#: Gauges that count work in flight: raised when it starts and lowered when it ends, by
#: the process doing it. The work dies with the process, so starting again from zero IS
#: the truth. Anything else moved by ``inc()`` / ``dec()`` alone counts events under a
#: name that states a quantity (``gauges_counting_events``).
IN_FLIGHT_GAUGES: dict[str, str] = {
    "browser_sessions_active": "browser sessions a worker holds open; they close with it",
    "http_requests_in_progress": "requests being served; none outlives its process",
    "subagent_active_count": "sub-agent runs in progress in the worker that started them",
    "voice_websocket_connections_active": "open voice sockets; a restart closes them",
}


def _load_dashboard_walker() -> Any:
    """Reuse the observability validator's panel walker (nested rows included)."""
    path = REPO_ROOT / "scripts" / "observability" / "validate_observability.py"
    spec = importlib.util.spec_from_file_location("validate_observability", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rel(path: Path) -> str:
    """Repo-relative display path, falling back to the basename off-tree (tests)."""
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


class MetricDefinition(NamedTuple):
    """One ``prometheus_client`` metric as the code declares it.

    A named tuple, not a dataclass: the guards load this script by path without
    registering it in ``sys.modules``, where a dataclass under postponed
    annotations cannot resolve its own module.

    Attributes:
        name: The name given to the constructor.
        kind: ``Counter``, ``Gauge``, ``Histogram``, ``Summary``, ``Info`` or ``Enum``.
        labels: The label names, or None when one of them could not be read.
        multiprocess_mode: A gauge's mode across workers, None when not declared.
        variable: The module-level name the metric is bound to, None when unbound.
        file: Repo-relative defining file.
        line: Line of the constructor call.
    """

    name: str
    kind: str
    labels: tuple[str, ...] | None
    multiprocess_mode: str | None
    variable: str | None
    file: str
    line: int

    @property
    def series(self) -> tuple[str, ...]:
        """The series names Prometheus exposes for this metric."""
        if self.kind == "Counter":
            return (self.name.removesuffix("_total") + "_total",)
        if self.kind == "Histogram":
            return tuple(self.name + suffix for suffix in ("_bucket", "_count", "_sum"))
        if self.kind == "Summary":
            return (self.name, self.name + "_count", self.name + "_sum")
        if self.kind == "Info":
            return (self.name + "_info",)
        return (self.name,)


def _string_constants(tree: ast.Module) -> dict[str, str]:
    """Module-level ``NAME = "value"`` bindings, annotated or not."""
    found: dict[str, str] = {}
    for node in tree.body:
        target: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        value = getattr(node, "value", None)
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            found[target.id] = value.value
    return found


def _label_names(node: ast.expr | None, constants: dict[str, str]) -> tuple[str, ...] | None:
    """A metric's label names; None when an element is neither a literal nor a known constant."""
    if node is None:
        return ()
    if not isinstance(node, ast.List | ast.Tuple):
        return None
    names: list[str] = []
    for element in node.elts:
        if isinstance(element, ast.Constant) and isinstance(element.value, str):
            names.append(element.value)
        elif isinstance(element, ast.Name) and element.id in constants:
            names.append(constants[element.id])
        else:
            return None
    return tuple(names)


def _parse_source(path: Path) -> ast.Module:
    """Parse one source file, refusing an interpreter that cannot read the tree.

    The backend targets one Python version and uses its syntax. Skipping a file
    the running interpreter cannot parse made the measurement lie in silence:
    under a 3.13 interpreter 327 files of this tree were dropped, six metrics
    with them, and every figure read as a success (measured 2026-12-03).
    """
    try:
        return ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as error:
        raise RuntimeError(
            f"{_rel(path)} does not parse under Python {sys.version.split()[0]} "
            f"(line {error.lineno}: {error.msg}). Run this script with the project's "
            "interpreter (apps/api/.venv)."
        ) from error


def _definition(
    node: ast.Call, constants: dict[str, str], bound: dict[int, str], path: Path
) -> MetricDefinition | None:
    """The metric a constructor call declares; None when the call is no metric."""
    func = node.func
    kind = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    first = node.args[0] if node.args else None
    if (
        kind not in METRIC_FACTORIES
        or not isinstance(first, ast.Constant)
        or not isinstance(first.value, str)
    ):
        return None
    keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
    labels = node.args[2] if len(node.args) > 2 else keywords.get("labelnames")
    mode = keywords.get("multiprocess_mode")
    return MetricDefinition(
        name=first.value,
        kind=str(kind),
        labels=_label_names(labels, constants),
        multiprocess_mode=mode.value if isinstance(mode, ast.Constant) else None,
        variable=bound.get(id(node)),
        file=_rel(path),
        line=node.lineno,
    )


class _Scan(NamedTuple):
    """What one walk of the source tree read.

    Attributes:
        definitions: The metrics declared, by name.
        read: Every identifier and attribute name the tree reads.
        references: How many times each identifier is read.
        moves: Per identifier, the gauge methods called on it and how many of its reads
            each one accounts for.
    """

    definitions: dict[str, MetricDefinition]
    read: frozenset[str]
    references: dict[str, int]
    moves: dict[str, dict[str, int]]


def _receivers(node: ast.expr) -> list[str]:
    """The identifiers a method is called on: ``g``, ``g.labels(...)``, ``(a if c else b)``."""
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.IfExp):
        return _receivers(node.body) + _receivers(node.orelse)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "labels"
    ):
        return _receivers(node.func.value)
    return []


@functools.lru_cache(maxsize=4)
def _scan(root: Path) -> _Scan:
    """One walk of the tree: the metrics it declares, and how every identifier is read."""
    field_names = root / "core" / "field_names.py"
    shared = _string_constants(_parse_source(field_names)) if field_names.exists() else {}
    found: dict[str, MetricDefinition] = {}
    read: set[str] = set()
    references: dict[str, int] = {}
    moves: dict[str, dict[str, int]] = {}
    for path in sorted(root.rglob("*.py")):
        tree = _parse_source(path)
        constants = {**shared, **_string_constants(tree)}
        nodes = list(ast.walk(tree))
        bound = {
            id(node.value): target.id
            for node in nodes
            if isinstance(node, ast.Assign | ast.AnnAssign)
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
            if isinstance(target, ast.Name) and node.value is not None
        }
        for node in nodes:
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                read.add(node.id)
                references[node.id] = references.get(node.id, 0) + 1
            elif isinstance(node, ast.Attribute):
                read.add(node.attr)
                if node.attr in GAUGE_METHODS:
                    for receiver in _receivers(node.value):
                        methods = moves.setdefault(receiver, {})
                        methods[node.attr] = methods.get(node.attr, 0) + 1
            elif isinstance(node, ast.Call):
                definition = _definition(node, constants, bound, path)
                if definition is not None:
                    found.setdefault(definition.name, definition)
    return _Scan(found, frozenset(read), references, moves)


def metric_definitions(src_dir: Path | None = None) -> dict[str, MetricDefinition]:
    """Every metric the code declares, with its kind and its label names.

    Parsed with AST rather than a regex: the constructors span several lines
    and carry comments, and a regex over source text cannot tell a metric
    constructor from a call that merely ends in one of those names. Measured
    2026-08-29 on this tree: 490 with AST against 491 with a regex, the extra
    entry being ``ZoneInfo("UTC")`` read as an ``Info`` metric.

    A label written as a constant (``FIELD_NODE_NAME``) is resolved in the
    defining module first, then in ``core/field_names.py``.

    Args:
        src_dir: Backend source root; defaults to ``apps/api/src``.

    Returns:
        Mapping of metric name to its definition, the first one met winning.
    """
    return dict(_scan(src_dir or SRC_DIR).definitions)


def gauges_counting_events(
    src_dir: Path | None = None, in_flight: Mapping[str, str] | None = None
) -> list[str]:
    """Gauges only ever moved by ``inc()`` / ``dec()`` that are not work in flight.

    Such a gauge holds "raised minus lowered since this process started". That is the
    truth for work in flight, which ends with the process. For rows that outlive it the
    figure restarts from zero with every worker and goes below it on the deletion of an
    older row: five gauges named "how many spaces, documents and sources exist" said that
    on 2026-12-03, and their panels showed zero after every deployment (ADR-185).

    Exact on what it reads: a gauge with one use this walk cannot name (handed to a
    function, held in a tuple, bound to another name) is left out.

    Args:
        src_dir: Backend source root; defaults to ``apps/api/src``.
        in_flight: The gauges declared as work in flight; defaults to
            :data:`IN_FLIGHT_GAUGES`.

    Returns:
        The sorted names of the gauges to set from a reading, or to declare.
    """
    declared = IN_FLIGHT_GAUGES if in_flight is None else in_flight
    return sorted(set(_event_moved_gauges(src_dir)) - set(declared))


def stale_in_flight_gauges(
    src_dir: Path | None = None, in_flight: Mapping[str, str] | None = None
) -> list[str]:
    """Declared in-flight gauges that no longer are gauges moved by ``inc()`` / ``dec()`` alone.

    Args:
        src_dir: Backend source root; defaults to ``apps/api/src``.
        in_flight: The declaration to check; defaults to :data:`IN_FLIGHT_GAUGES`.

    Returns:
        The sorted names to remove from the declaration.
    """
    declared = IN_FLIGHT_GAUGES if in_flight is None else in_flight
    return sorted(set(declared) - set(_event_moved_gauges(src_dir)))


def _event_moved_gauges(src_dir: Path | None) -> list[str]:
    scan = _scan(src_dir or SRC_DIR)
    found: list[str] = []
    for definition in scan.definitions.values():
        if definition.kind != "Gauge" or definition.variable is None:
            continue
        methods = scan.moves.get(definition.variable, {})
        every_use_named = sum(methods.values()) == scan.references.get(definition.variable, 0)
        if methods and every_use_named and set(methods) <= {"inc", "dec"}:
            found.append(definition.name)
    return found


def metrics_without_writer(src_dir: Path | None = None) -> list[str]:
    """Metrics bound to a name that no code ever reads back: nothing can write them.

    ``hitl_resumption_total = Counter(...)`` with no ``hitl_resumption_total``
    anywhere else is a series that stays absent for ever, and a panel over it
    reads as a healthy silence. Four were found on 2026-12-03, three of them on
    a dashboard. A name listed in ``__all__`` is a string, not a read; an import
    is not a read either.

    This is the exact half of the question. A metric whose only writer is a
    function nobody calls needs a reachability analysis this script does not do.

    Args:
        src_dir: Backend source root; defaults to ``apps/api/src``.

    Returns:
        The sorted metric names with no reader of their binding.
    """
    scan = _scan(src_dir or SRC_DIR)
    return sorted(
        definition.name
        for definition in scan.definitions.values()
        if definition.variable is not None and definition.variable not in scan.read
    )


def metrics_defined_in_code(src_dir: Path | None = None) -> dict[str, str]:
    """Return ``{metric_name: repo-relative defining file}`` for every code metric.

    Args:
        src_dir: Backend source root; defaults to ``apps/api/src``.

    Returns:
        Mapping of metric name to the file that defines it.
    """
    return {name: definition.file for name, definition in metric_definitions(src_dir).items()}


def coverage_rule_files() -> list[Path]:
    """The rule files Prometheus loads — the ``rule_files`` of ``prometheus.yml``.

    Only a loaded rule reaches an operator. Every ``*.yml`` of the directory used
    to count, the dormant legacy catalogues and the unmounted product alerts
    included (audit AC-006), so a metric read by a rule that never evaluates
    would have looked wired.
    """
    walker = _load_dashboard_walker()
    files: list[Path] = walker._live_rule_files()
    return files


def _rules(path: Path) -> list[dict[str, Any]]:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:  # pragma: no cover - validated by the observability guard
        return []
    return [rule for group in (doc or {}).get("groups") or [] for rule in group.get("rules") or []]


def _rule_expressions() -> list[str]:
    """PromQL from the loaded rule files — expressions only, never comments.

    Reading the YAML as raw text would let a metric mentioned in a comment
    ("# TODO: wire foo_total to a panel") count as coverage, which defeats the
    guard: the metric would look wired while reaching no operator.
    """
    return [
        rule["expr"]
        for path in coverage_rule_files()
        for rule in _rules(path)
        if isinstance(rule.get("expr"), str)
    ]


def observability_corpus() -> str:
    """Every dashboard panel expression plus every Prometheus rule expression."""
    walker = _load_dashboard_walker()
    parts: list[str] = []
    for dashboard in sorted(walker.DASHBOARD_DIR.glob("*.json")):
        data = json.loads(dashboard.read_text(encoding="utf-8"))
        parts.extend(walker._iter_panel_exprs(data.get("panels", []) or []))
    parts.extend(_rule_expressions())
    return "\n".join(parts)


def uncovered_metrics(
    defined: dict[str, str] | None = None,
    corpus: str | None = None,
    definitions: dict[str, MetricDefinition] | None = None,
) -> list[str]:
    """Metric names defined in code but referenced nowhere in observability.

    A counter declared without its ``_total`` suffix is exposed WITH it
    (``prometheus_client`` adds it), so a panel reads ``foo_total`` while the
    code says ``foo``: the kind is read from the definitions to match that
    series too. Before, four such counters sat in the baseline as blind while
    a dashboard drew them (measured 2026-12-03).

    Args:
        defined: ``{metric name: file}``; every metric of the tree by default.
        corpus: The expressions to search; every dashboard and loaded rule by default.
        definitions: The definitions the kinds are read from; those of the tree
            when ``defined`` is left out, none otherwise.

    Returns:
        The sorted names no expression reads.
    """
    if definitions is None:
        definitions = metric_definitions() if defined is None else {}
    defined = defined if defined is not None else {n: d.file for n, d in definitions.items()}
    blob = corpus if corpus is not None else observability_corpus()
    missing = []
    for name in defined:
        names = {name + suffix for suffix in EXPOSED_SUFFIXES}
        if name in definitions:
            names.update(definitions[name].series)
        pattern = "|".join(re.escape(candidate) for candidate in sorted(names))
        if not re.search(rf"\b(?:{pattern})\b", blob):
            missing.append(name)
    return sorted(missing)


# ---------------------------------------------------------------------------
# The other direction: every series an operator is shown has a producer (AC-006)
# ---------------------------------------------------------------------------

#: Grafana datasource values whose targets are PromQL (the rest is LogQL, TraceQL, SQL).
PROMETHEUS_DATASOURCES = frozenset({"prometheus", "$datasource"})

#: What a target naming no datasource reads: Grafana's default, provisioned as
#: Prometheus (``grafana/provisioning/datasources/datasources.yml``, ``isDefault``).
DEFAULT_DATASOURCE = "prometheus"

#: Series families no LIA code defines, each with what produces it: a scrape job of
#: prometheus.yml, or Tempo's metrics generator writing span metrics remotely. The
#: guard checks every producer named here is configured, so the list cannot hold a
#: family nothing feeds any more.
EXTERNAL_PRODUCERS: dict[str, str] = {
    "container_": "job:cadvisor",
    "node_": "job:node",
    # The host's lia-tunnel-metrics timer writes them for node-exporter's textfile
    # collector (infrastructure/logwatch/systemd, ADR-119 amendment 2026-11-20).
    "lia_tunnel_": "job:node",
    # The backup sidecar's hook writes them beside, for the same collector
    # (infrastructure/observability/backup, ADR-119 amendment 2026-12-26).
    "lia_backup_": "job:node",
    "pg_": "job:postgresql",
    "redis_": "job:redis",
    "probe_": "job:blackbox",
    "prometheus_": "job:prometheus",
    "alertmanager_": "job:alertmanager",
    "loki_": "job:loki",
    "tempo_": "job:tempo",
    "traces_spanmetrics_": "remote_write:infrastructure/observability/tempo/tempo.yml",
}

#: Series Prometheus writes itself: `up` for every target it scrapes, `ALERTS` for
#: every alerting rule whose condition holds (pending or firing).
SYNTHETIC_SERIES = frozenset({"up", "ALERTS"})

_PROMQL_NOISE = (
    re.compile(r"#[^\n]*"),  # comments of multi-line rule expressions
    re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`[^`]*`'),  # string literals
    re.compile(r"\$\{[^}]*\}|\$\w+"),  # Grafana variables
    re.compile(r"\{[^{}]*\}"),  # label matchers
    re.compile(r"\[[^\]]*\]"),  # ranges and subqueries
    re.compile(r"\b(?:by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)"),
)
_PROMQL_KEYWORDS = frozenset(
    {"by", "without", "on", "ignoring", "group_left", "group_right", "offset", "bool", "and",
     "or", "unless", "atan2", "inf", "nan", "Inf", "NaN"}
)  # fmt: skip
_SERIES_TOKEN = re.compile(r"\b([a-zA-Z_:][a-zA-Z0-9_:]*)\b(?!\s*\()")


def series_read(expr: str) -> set[str]:
    """The series names a PromQL expression reads — never a function, label or variable."""
    for noise in _PROMQL_NOISE:
        expr = noise.sub(" ", expr)
    return {token for token in _SERIES_TOKEN.findall(expr) if token not in _PROMQL_KEYWORDS}


def _datasource_kind(datasource: Any) -> str:
    """A datasource's type, else its uid — a target naming none reads the default."""
    if isinstance(datasource, dict):
        datasource = datasource.get("type") or datasource.get("uid")
    return str(datasource) if datasource else DEFAULT_DATASOURCE


def _panel_expressions(
    dashboard: Path, panels: list[dict[str, Any]], inherited: Any = None
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for panel in panels:
        datasource = panel.get("datasource") or inherited
        for target in panel.get("targets", []) or []:
            kind = _datasource_kind(target.get("datasource") or datasource)
            if "expr" in target and kind in PROMETHEUS_DATASOURCES:
                found.append((f"{dashboard.name}: {panel.get('title', '?')}", target["expr"]))
        found += _panel_expressions(dashboard, panel.get("panels", []) or [], datasource)
    return found


def prometheus_expressions(dashboard_dir: Path | None = None) -> list[tuple[str, str]]:
    """``(source, expr)`` for every PromQL target of a dashboard and every loaded rule.

    Args:
        dashboard_dir: Dashboards to read; the provisioned ones by default.

    Returns:
        Each expression with where it is shown, ``<dashboard>: <panel title>`` or
        ``<rule file>: <alert or record>``.
    """
    directory = dashboard_dir or _load_dashboard_walker().DASHBOARD_DIR
    found: list[tuple[str, str]] = []
    for dashboard in sorted(directory.glob("*.json")):
        data = json.loads(dashboard.read_text(encoding="utf-8"))
        found += _panel_expressions(dashboard, data.get("panels", []) or [])
    for path in coverage_rule_files():
        for rule in _rules(path):
            if isinstance(rule.get("expr"), str):
                found.append(
                    (f"{path.name}: {rule.get('alert') or rule.get('record')}", rule["expr"])
                )
    return found


def _produced_series() -> set[str]:
    """Every series the code exposes: each metric with the suffixes its family adds."""
    produced: set[str] = set()
    for name in metrics_defined_in_code():
        base = name.removesuffix("_total")
        for suffix in ("", "_total", "_bucket", "_count", "_sum", "_created"):
            produced |= {name + suffix, base + suffix}
    for path in coverage_rule_files():
        produced |= {rule["record"] for rule in _rules(path) if "record" in rule}
    return produced


def series_without_producer(
    expressions: list[tuple[str, str]] | None = None,
) -> dict[str, list[str]]:
    """Series read by a panel or a loaded rule that nothing produces.

    Args:
        expressions: ``(source, expr)`` pairs; every dashboard and loaded rule by default.

    Returns:
        ``{series: [sources]}`` — empty when every series has a producer.
    """
    produced = _produced_series()
    orphans: dict[str, list[str]] = {}
    for source, expr in expressions if expressions is not None else prometheus_expressions():
        for series in sorted(series_read(expr) - produced - SYNTHETIC_SERIES):
            if not any(series.startswith(prefix) for prefix in EXTERNAL_PRODUCERS):
                orphans.setdefault(series, []).append(source)
    return orphans


def unconfigured_external_producers() -> list[str]:
    """Declared external producers that nothing configures — the declaration must stay true."""
    scrape = yaml.safe_load((PROM_DIR / "prometheus.yml").read_text(encoding="utf-8")) or {}
    jobs = {config.get("job_name") for config in scrape.get("scrape_configs") or []}
    missing = []
    for prefix, producer in EXTERNAL_PRODUCERS.items():
        kind, _, where = producer.partition(":")
        if kind == "job" and where not in jobs:
            missing.append(f"{prefix} names scrape job {where!r}, absent from prometheus.yml")
        elif kind == "remote_write" and "remote_write" not in (REPO_ROOT / where).read_text(
            encoding="utf-8"
        ):
            missing.append(f"{prefix} names a remote write {where} does not configure")
    return missing


def load_baseline() -> list[str]:
    """The allowlist of metrics knowingly not wired to any dashboard."""
    if not BASELINE_PATH.exists():
        return []
    return list(json.loads(BASELINE_PATH.read_text(encoding="utf-8"))["uncovered"])


def _write_baseline(uncovered: list[str]) -> None:
    """Persist the shrink-only allowlist (sorted, with its own doc header)."""
    payload = {
        "_doc": (
            "Metrics defined in code that no dashboard, recording rule or alert "
            "references. Enforced by tests/unit/test_metric_coverage_ratchet_guard.py. "
            "SHRINK-ONLY: wire a metric to a panel and remove it here (run "
            "`task ratchet:metrics`). Adding an entry means shipping a metric nobody "
            "can see — justify it in review."
        ),
        "uncovered": sorted(uncovered),
    }
    # LF whatever the platform: the file is `eol=lf`, and a CRLF copy written on
    # Windows reads as wholly changed until Git normalises it.
    BASELINE_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")


def _update_baseline(defined: dict[str, str], missing: list[str]) -> int:
    """Shrink the baseline to what is still uncovered; never add an entry.

    Mirrors ``update_file_size_baseline.py``: absorbing a newly blind metric here
    would turn the ratchet into a rubber stamp — the exact failure mode ADR-148
    was about, a signal disappearing with nobody noticing. A new uncovered metric
    must be wired to a panel, or added by hand with a reason in review.
    """
    previous = set(load_baseline())
    kept = sorted(previous & set(missing))
    unlisted = sorted(set(missing) - previous)
    for name in sorted(previous - set(missing)):
        print(f"  removed (now covered): {name}")
    _write_baseline(kept)
    print(f"baseline: {len(previous)} -> {len(kept)} entries")
    if unlisted:
        print(f"\nREFUSED to add {len(unlisted)} newly blind metric(s):")
        for name in unlisted:
            print(f"  - {name}  ({defined[name]})")
        print("Wire each to a panel, or add it to the baseline by hand with a reason.")
        return 1
    return 0


def _check_producers() -> int:
    """Refuse a series read with no producer, or a declared producer nothing configures."""
    orphans = series_without_producer()
    unconfigured = unconfigured_external_producers()
    events = gauges_counting_events()
    stale = stale_in_flight_gauges()
    if not orphans and not unconfigured and not events and not stale:
        print("producers: every series a panel or a loaded rule reads has a producer.")
        return 0
    print(
        f"::error::{len(orphans)} series read with no producer, "
        f"{len(unconfigured)} declared producer(s) not configured, "
        f"{len(events)} gauge(s) counting events, {len(stale)} stale in-flight declaration(s):"
    )
    for series, sources in sorted(orphans.items()):
        print(f"  {series}  <- {', '.join(sorted(sources))}")
    for problem in unconfigured:
        print(f"  {problem}")
    for name in events:
        print(
            f"  {name} is only ever moved by inc()/dec(): set it from a reading, "
            "or declare it in IN_FLIGHT_GAUGES with what makes it work in flight"
        )
    for name in stale:
        print(f"  {name} is declared in IN_FLIGHT_GAUGES and is no longer such a gauge")
    return 1


def main(argv: list[str] | None = None) -> int:
    """Print the coverage report; ``--update`` shrinks the ratchet baseline."""
    args = argv if argv is not None else sys.argv[1:]
    if "--producers" in args:
        return _check_producers()
    definitions = metric_definitions()
    defined = {name: definition.file for name, definition in definitions.items()}
    missing = uncovered_metrics(defined, definitions=definitions)
    covered = len(defined) - len(missing)

    if "--json" in args:
        print(json.dumps({"defined": len(defined), "covered": covered, "uncovered": missing}))
        return 0

    if "--update" in args:
        return _update_baseline(defined, missing)

    print(f"defined={len(defined)} covered={covered} uncovered={len(missing)}")
    print(f"coverage: {100 * covered / len(defined):.1f}%")
    for name in missing:
        print(f"  {name}  ({defined[name]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
