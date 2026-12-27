"""Every series a core alert reads through a range function exists from boot (ADR-119).

``increase()`` and ``rate()`` read the DIFFERENCE between two samples. A labelled counter
has no series until its first event, and that event creates it WITH its value: the first
sample Prometheus ever reads already holds it, so the event that created the series is
never counted. Measured in production on 2026-11-25: six embedding refusals at boot gave
``embedding_call_outcomes_total{outcome="failed"}`` a first sample of 6, and
``EmbeddingOperationsFailing`` (three in 30 minutes) read 0 for the whole hour.
``SystemKnowledgeIndexationFailing``, whose failures only ever happen at boot, could not
fire at all. After a restart the same happens again: a series reborn with the value its
previous life ended on is read as no change.

The fix is the one four modules once applied by hand (``password_reset_policy``,
``turnstile_gate``, ``drive_push``, ``heartbeat_wake_sweep``): export every series an
alert reads at zero before its first event, now through ONE door, ``export_at_zero``
(a bare ``.labels()`` anywhere else is refused). This guard makes it the rule. In a fresh
interpreter it does what every worker does before it serves — import the application,
then import what the startup steps import inside their functions (ADR-123: the lifespan
runs them all before it yields, so a job module the scheduler step registers is imported
then; a step behind a switch is taken as switched on, and a capability switched off
emits nothing to read) — reads what the registry holds, and requires, for every rule of
``alerts-core.yml`` that reads an API counter through ``increase()``, ``rate()`` or
``irate()``, a series matching the selector's matchers, each alternative of a literal
``=~`` alternation included — and, since those functions read each series apart, every
label set a producer writes whole as literals at a ``.labels()`` call the selector reads
(a vocabulary written by hand drifts: the first one missed two of five operations). A
module imported only at its first event exports too late.

Two declared escapes, each with its written reason:

* ``EXPORTED_BY_PRODUCER``: the label is only known to the object that emits the series
  (an embedding model, a provider and a schema...), which exports the series when it is
  built or first sees the label. The named test must exist: it is the proof.
* ``EXEMPT``: a sustained-rate rule over labels nobody can enumerate; a series born
  during an incident is read from its second sample, inside the rule's own window.
"""

from __future__ import annotations

import ast
import functools
import itertools
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests._repo_paths import find_apps_api_root, repo_root_or_skip

API_ROOT = find_apps_api_root()
REPO_ROOT = repo_root_or_skip()
CORE_RULES = REPO_ROOT / "infrastructure" / "observability" / "prometheus" / "alerts-core.yml"
TESTS_ROOT = API_ROOT / "tests"

#: Series only their producer can name, exported when it is built or first meets the
#: label — metric → the test proving the export. A pair whose very first event is the
#: one an alert reads stays unseen: the second is seen.
EXPORTED_BY_PRODUCER: dict[str, str] = {
    # The instance knows its model; every instance is built at boot.
    "embedding_call_outcomes_total": "test_building_the_embeddings_exports_its_outcome_series",
    # A node's first accounted call exports its hole series.
    "llm_calls_without_usage_total": "test_an_accounted_call_exports_its_node_hole_series",
    # An API's first call, accounted or served from cache, exports its series.
    "google_api_calls_unaccounted_total": "test_a_tracked_call_exports_its_unaccounted_series",
    # A provider and schema's first settled response exports their form series.
    "llm_structured_output_outcomes_total": "test_a_settled_pair_exports_its_form_series",
    # Each Claude stream start exports its model's series.
    "llm_cache_write_breakdown_missing_total": "test_a_stream_start_exports_its_model_series",
    # A surface outside the graph is a task type, a slot or a route constant, named where
    # its run is filed: its first filed run exports its outcome series.
    "lia_out_of_turn_runs_total": "test_a_filed_out_of_turn_run_exports_its_surface_series",
}

#: Rules a born series cannot fool — metric → why.
EXEMPT: dict[str, str] = {
    "http_requests_total": (
        "method x endpoint x status has no list; HighErrorRate is a 5-minute ratio held "
        "for 5 minutes, which reads a series born during an incident from its second sample"
    ),
    "llm_api_errors_total": (
        "provider x error_type is met at the first failure; LLMAPIFailureRateHigh is a "
        "30-minute share that needs at least 10 calls and holds for 10 minutes, so one "
        "failure read from its second sample moves nothing"
    ),
    "llm_api_calls_total": (
        "model x node x status has no list; the same rule's denominator and its floor of calls"
    ),
}

_BOOT_DUMP = """
import importlib
import json
import sys

import src.main  # noqa: F401 - the import every worker performs at boot
from prometheus_client import REGISTRY

for module in sys.argv[2:]:
    importlib.import_module(module)
families = {}
for family in REGISTRY.collect():
    families[family.name] = [[sample.name, sample.labels] for sample in family.samples]
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(families, handle)
"""
#: Where the boot sequence lives: the lifespan and its step modules (ADR-123).
_BOOT_SEQUENCE = (
    API_ROOT / "src" / "main.py",
    *sorted((API_ROOT / "src" / "infrastructure" / "startup").glob("*.py")),
)

_RANGE_SELECTOR = re.compile(
    r"\b(?:increase|rate|irate)\(\s*([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(?:\{([^}]*)\})?\s*\["
)
_MATCHER = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*(=~|!~|!=|=)\s*"((?:[^"\\]|\\.)*)"')
# No regex metacharacter: ``5..`` is a pattern, ``sort|brief`` two literals.
_LITERAL_ALTERNATION = re.compile(r"^[A-Za-z0-9_:-]+(?:\|[A-Za-z0-9_:-]+)*$")
_SAMPLE_SUFFIXES = ("_total", "_bucket", "_count", "_sum", "_created")


@dataclass(frozen=True)
class Selector:
    """One series selector an alert reads through a range function."""

    alert: str
    metric: str
    matchers: tuple[tuple[str, str, str], ...]

    @property
    def ident(self) -> str:
        """A stable test id."""
        return f"{self.alert}:{self.metric}"


def range_selectors(rules: Iterable[Mapping[str, Any]]) -> list[Selector]:
    """Every selector read through ``increase()``, ``rate()`` or ``irate()``.

    Args:
        rules: Alerting rules (mappings with ``alert`` and ``expr``).

    Returns:
        The selectors, one per occurrence, in rule order (duplicates removed).
    """
    found: dict[tuple[str, str, tuple[tuple[str, str, str], ...]], Selector] = {}
    for rule in rules:
        if "alert" not in rule:
            continue
        for metric, body in _RANGE_SELECTOR.findall(str(rule["expr"])):
            matchers = tuple(_MATCHER.findall(body or ""))
            selector = Selector(str(rule["alert"]), metric, matchers)
            found.setdefault((selector.alert, metric, matchers), selector)
    return list(found.values())


def required_label_sets(selector: Selector) -> list[dict[str, str]] | None:
    """The label values the series this selector reads must carry.

    An equality names one value; a ``=~`` alternation of literals names each of its
    alternatives, every one a series of its own. Negative matchers name nothing.

    Args:
        selector: The selector.

    Returns:
        One mapping per required series, or None when a regular expression cannot be
        enumerated (the metric then needs a declaration).
    """
    positive: list[tuple[str, list[str]]] = []
    for label, op, value in selector.matchers:
        if op == "=":
            positive.append((label, [value]))
        elif op == "=~":
            if not _LITERAL_ALTERNATION.match(value):
                return None
            positive.append((label, value.split("|")))
    if not positive:
        return [{}]
    labels = [label for label, _ in positive]
    return [
        dict(zip(labels, values, strict=True))
        for values in itertools.product(*(values for _, values in positive))
    ]


def _negatives_hold(labels: Mapping[str, str], selector: Selector) -> bool:
    for label, op, value in selector.matchers:
        actual = labels.get(label, "")
        if op == "!=" and actual == value:
            return False
        if op == "!~" and re.fullmatch(value, actual):
            return False
    return True


def missing_series(
    selector: Selector, samples: Iterable[Mapping[str, str]]
) -> list[dict[str, str]] | None:
    """The required label sets no exported series carries.

    Args:
        selector: The selector an alert reads.
        samples: The label sets exported under the selector's sample name.

    Returns:
        The missing label sets (empty when every one exists), or None when the
        selector cannot be enumerated.
    """
    required = required_label_sets(selector)
    if required is None:
        return None
    present = [labels for labels in samples if _negatives_hold(labels, selector)]
    return [
        wanted
        for wanted in required
        if not any(all(labels.get(k) == v for k, v in wanted.items()) for labels in present)
    ]


def family_of(metric: str) -> str:
    """The registry family a sample name belongs to (``x_total`` → ``x``)."""
    for suffix in _SAMPLE_SUFFIXES:
        if metric.endswith(suffix):
            return metric[: -len(suffix)]
    return metric


def _core_rules() -> list[dict[str, Any]]:
    document = yaml.safe_load(CORE_RULES.read_text(encoding="utf-8"))
    return [rule for group in document["groups"] for rule in group["rules"]]


_METRIC_FACTORIES = frozenset({"Counter", "Gauge", "Histogram", "Summary"})


@functools.cache
def _source_paths() -> tuple[Path, ...]:
    return tuple(sorted((API_ROOT / "src").rglob("*.py")))


def _constructed_family(node: ast.AST) -> str | None:
    """The family a metric constructor call defines, or None for any other node."""
    if not isinstance(node, ast.Call) or not node.args:
        return None
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    first = node.args[0]
    if name in _METRIC_FACTORIES and isinstance(first, ast.Constant):
        return family_of(str(first.value))
    return None


@functools.cache
def _metrics_defined_in_code() -> frozenset[str]:
    """Families the API source defines (AST over every constructor call)."""
    families: set[str] = set()
    for path in _source_paths():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8", errors="replace"))):
            family = _constructed_family(node)
            if family is not None:
                families.add(family)
    return frozenset(families)


def metric_variables(paths: Iterable[Path]) -> dict[str, set[str]]:
    """The names metrics are assigned to at module level.

    Args:
        paths: Python files to read.

    Returns:
        Variable name → the families defined under that name.
    """
    found: dict[str, set[str]] = {}
    for path in paths:
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets: list[ast.expr]
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            family = _constructed_family(node.value) if node.value is not None else None
            if family is None:
                continue
            for target in targets:
                if isinstance(target, ast.Name):
                    found.setdefault(target.id, set()).add(family)
    return found


def literal_label_sets(
    paths: Iterable[Path], variables: Mapping[str, set[str]]
) -> dict[str, list[tuple[str, dict[str, str]]]]:
    """The label sets a ``.labels()`` call writes whole as literals.

    A value passed through a variable is not enumerable here: the vocabulary it comes
    from is the producer's to export. A call whose every label is a literal names a
    series the export at zero must already hold, or its first event goes unseen.

    Args:
        paths: Python files to read.
        variables: Metric variable → families (``metric_variables``).

    Returns:
        Family → ``(path:line, labels)`` for each such call.
    """
    found: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            owner = node.func.value
            name = owner.id if isinstance(owner, ast.Name) else getattr(owner, "attr", None)
            if node.func.attr != "labels" or name not in variables or node.args:
                continue
            labels: dict[str, str] = {}
            for keyword in node.keywords:
                value = keyword.value
                if keyword.arg is None or not isinstance(value, ast.Constant):
                    break
                if not isinstance(value.value, str):
                    break
                labels[keyword.arg] = value.value
            else:
                if labels:
                    for family in variables[str(name)]:
                        found.setdefault(family, []).append(
                            (f"{path.as_posix()}:{node.lineno}", labels)
                        )
    return found


@functools.cache
def _literal_sets() -> dict[str, list[tuple[str, dict[str, str]]]]:
    sources = _source_paths()
    return literal_label_sets(sources, metric_variables(sources))


def selector_admits(selector: Selector, labels: Mapping[str, str]) -> bool:
    """Whether a series carrying these label values is one the selector reads.

    Args:
        selector: The selector an alert reads.
        labels: Label values a producer writes (a label it does not name is admitted).

    Returns:
        True when every matcher of the selector holds for the named labels.
    """
    for label, op, value in selector.matchers:
        actual = labels.get(label)
        if actual is None:
            continue
        if (op == "=" and actual != value) or (op == "!=" and actual == value):
            return False
        matched = re.fullmatch(value, actual) is not None
        if (op == "=~" and not matched) or (op == "!~" and matched):
            return False
    return True


def bare_label_statements(paths: Iterable[Path]) -> list[str]:
    """Statements that call ``.labels()`` and discard the child: a series export.

    Args:
        paths: Python files to read.

    Returns:
        ``path:line`` for each such statement, in path order.
    """
    found: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "labels"
            ):
                found.append(f"{path.as_posix()}:{node.lineno}")
    return found


def boot_step_imports(paths: Iterable[Path]) -> list[str]:
    """The ``src`` modules a boot step imports inside a function.

    Args:
        paths: The lifespan module and the startup step modules.

    Returns:
        Module names, sorted and unique.
    """
    modules: set[str] = set()
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(function):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("src."):
                    modules.add(str(node.module))
                elif isinstance(node, ast.Import):
                    modules.update(a.name for a in node.names if a.name.startswith("src."))
    return sorted(modules)


SELECTORS = range_selectors(_core_rules())


@pytest.fixture(scope="module")
def boot_registry(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[dict[str, str]]]:
    """Sample name → label sets, as a worker's registry holds them right after boot."""
    out = tmp_path_factory.mktemp("boot_registry") / "families.json"
    env = os.environ.copy()
    env.pop("PROMETHEUS_MULTIPROC_DIR", None)
    completed = subprocess.run(
        [sys.executable, "-c", _BOOT_DUMP, str(out), *boot_step_imports(_BOOT_SEQUENCE)],
        cwd=API_ROOT,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-3000:]
    families: dict[str, list[list[Any]]] = json.loads(out.read_text(encoding="utf-8"))
    by_sample: dict[str, list[dict[str, str]]] = {"__families__": []}
    for family, samples in families.items():
        by_sample["__families__"].append({"family": family})
        for sample_name, labels in samples:
            by_sample.setdefault(sample_name, []).append(dict(labels))
    return by_sample


def _registered(registry: Mapping[str, list[dict[str, str]]]) -> set[str]:
    return {entry["family"] for entry in registry["__families__"]}


@pytest.mark.parametrize("selector", SELECTORS, ids=[s.ident for s in SELECTORS])
def test_every_series_an_alert_reads_exists_at_boot(
    selector: Selector, boot_registry: dict[str, list[dict[str, str]]]
) -> None:
    """A series an alert reads exists before its first event, or is declared."""
    family = family_of(selector.metric)
    if family not in _registered(boot_registry):
        assert family not in _metrics_defined_in_code(), (
            f"{selector.metric} is defined in apps/api/src but not registered by the boot "
            "import: a worker would export nothing for it."
        )
        return  # produced outside the API (cAdvisor, node-exporter, Loki, Alertmanager…)
    if selector.metric in EXEMPT or selector.metric in EXPORTED_BY_PRODUCER:
        return
    missing = missing_series(selector, boot_registry.get(selector.metric, []))
    assert missing is not None, (
        f"{selector.ident}: a matcher no list can enumerate — export the series or declare "
        "the metric in EXEMPT with its reason."
    )
    assert not missing, (
        f"{selector.ident} reads series that do not exist at boot: {missing}. Export them "
        "at zero where their vocabulary lives (``export_at_zero``), or "
        "declare the metric in EXPORTED_BY_PRODUCER with the test that proves its export."
    )


@pytest.mark.parametrize("selector", SELECTORS, ids=[s.ident for s in SELECTORS])
def test_every_literal_label_set_an_alert_reads_exists_at_boot(
    selector: Selector, boot_registry: dict[str, list[dict[str, str]]]
) -> None:
    """A value a producer writes as a literal belongs to the vocabulary exported at zero.

    ``rate()`` and ``increase()`` read each series apart: a series the export forgot is
    born with its first event, which no sum over the others brings back.
    """
    if selector.metric in EXEMPT or selector.metric in EXPORTED_BY_PRODUCER:
        return
    samples = boot_registry.get(selector.metric, [])
    missing = [
        f"{where} {labels}"
        for where, labels in _literal_sets().get(family_of(selector.metric), [])
        if selector_admits(selector, labels)
        and not any(all(s.get(k) == v for k, v in labels.items()) for s in samples)
    ]
    assert not missing, (
        f"{selector.ident}: these producers write series the export at zero does not "
        f"hold, so their first event goes unseen: {missing}. Add the values to the "
        "vocabulary export_at_zero reads."
    )


def test_a_series_whose_presence_is_the_event_is_absent_at_boot(
    boot_registry: dict[str, list[dict[str, str]]],
) -> None:
    """A rule on ``present_over_time`` reads a birth: exported at zero, it always fires."""
    read = [
        metric
        for rule in _core_rules()
        for metric in re.findall(r"present_over_time\(\s*([a-zA-Z_:][\w:]*)", str(rule["expr"]))
        if family_of(metric) in _metrics_defined_in_code()
    ]

    assert read, "no rule reads a presence: this guard would check nothing"
    assert {metric: boot_registry[metric] for metric in read if metric in boot_registry} == {}


def test_declarations_are_read_by_an_alert_and_still_needed(
    boot_registry: dict[str, list[dict[str, str]]],
) -> None:
    """A declaration no alert reads, or that boot already satisfies, is stale."""
    read = {selector.metric: selector for selector in SELECTORS}
    for metric in (*EXEMPT, *EXPORTED_BY_PRODUCER):
        assert metric in read, f"{metric} is declared but no core alert reads it"
    for metric in EXPORTED_BY_PRODUCER:
        missing = missing_series(read[metric], boot_registry.get(metric, []))
        assert missing, f"{metric} is exported at boot: drop it from EXPORTED_BY_PRODUCER"


def test_series_are_exported_at_zero_through_one_door() -> None:
    """A series is exported through ``export_at_zero``, never a loop of its own."""
    door = API_ROOT / "src" / "infrastructure" / "observability" / "series_at_zero.py"
    sources = [path for path in _source_paths() if path != door]
    assert (
        bare_label_statements(sources) == []
    ), "export the series through export_at_zero (series_at_zero.py), the one door"
    assert len(bare_label_statements([door])) == 1, "the door itself must still export"


def test_every_producer_declaration_names_a_test_that_exists() -> None:
    """The declaration is a pointer to a proof, never a promise."""
    corpus = "\n".join(
        path.read_text(encoding="utf-8", errors="replace") for path in TESTS_ROOT.rglob("test_*.py")
    )
    for metric, proof in EXPORTED_BY_PRODUCER.items():
        assert f"def {proof}(" in corpus, f"{metric}: no test named {proof}"


# --------------------------------------------------------------------------------------
# The guard's own logic, proven on fixtures that must fail.
# --------------------------------------------------------------------------------------

_RULES = [
    {
        "alert": "Fixture",
        "expr": 'sum(increase(x_total{outcome="failed", step=~"sort|brief"}[30m])) > 0'
        ' and rate(y_total{status=~"5.."}[5m]) > 0 and changes(z[5m]) > 0',
    }
]


def test_range_selectors_reads_increase_and_rate_but_not_changes() -> None:
    selectors = range_selectors(_RULES)
    assert [s.metric for s in selectors] == ["x_total", "y_total"]
    assert selectors[0].matchers == (("outcome", "=", "failed"), ("step", "=~", "sort|brief"))


def test_a_literal_alternation_requires_every_alternative() -> None:
    selector = range_selectors(_RULES)[0]
    samples = [{"outcome": "failed", "step": "sort"}]
    assert missing_series(selector, samples) == [{"outcome": "failed", "step": "brief"}]
    samples.append({"outcome": "failed", "step": "brief"})
    assert missing_series(selector, samples) == []


def test_a_born_series_absent_from_the_registry_is_missing() -> None:
    selector = range_selectors(_RULES)[0]
    assert missing_series(selector, []) == [
        {"outcome": "failed", "step": "sort"},
        {"outcome": "failed", "step": "brief"},
    ]


def test_a_regular_expression_cannot_be_enumerated() -> None:
    assert missing_series(range_selectors(_RULES)[1], [{"status": "500"}]) is None


def test_a_negative_matcher_excludes_a_series() -> None:
    selector = Selector("Fixture", "w_total", (("reason", "!=", "noise"),))
    assert missing_series(selector, [{"reason": "noise"}]) == [{}]
    assert missing_series(selector, [{"reason": "real"}]) == []


def test_boot_step_imports_reads_imports_inside_functions_only(tmp_path: Path) -> None:
    step = tmp_path / "step.py"
    step.write_text(
        "from src.top import never\n"
        "def register(s):\n"
        "    from src.jobs.sweep import run\n"
        "    import src.jobs.other\n"
        "    from os import path\n",
        encoding="utf-8",
    )
    assert boot_step_imports([step]) == ["src.jobs.other", "src.jobs.sweep"]


def test_bare_label_statements_finds_an_export_and_ignores_a_count(tmp_path: Path) -> None:
    module = tmp_path / "module.py"
    module.write_text(
        "for outcome in OUTCOMES:\n"
        "    counter.labels(outcome=outcome)\n"
        "counter.labels(outcome='ok').inc()\n"
        "child = counter.labels(outcome='ok')\n",
        encoding="utf-8",
    )
    assert bare_label_statements([module]) == [f"{module.as_posix()}:2"]


def test_literal_label_sets_reads_whole_literal_calls_of_known_metrics(tmp_path: Path) -> None:
    module = tmp_path / "metrics.py"
    module.write_text(
        'failures = Counter("x_failures_total", "doc", ["operation"])\n'
        'count: Counter = Counter("y_total", "doc", ["kind", "reason"])\n'
        'failures.labels(operation="claim").inc()\n'
        "failures.labels(operation=op).inc()\n"
        'count.labels(kind="a", reason=why).inc()\n'
        'other.labels(operation="close").inc()\n',
        encoding="utf-8",
    )
    variables = metric_variables([module])
    assert variables == {"failures": {"x_failures"}, "count": {"y"}}
    assert literal_label_sets([module], variables) == {
        "x_failures": [(f"{module.as_posix()}:3", {"operation": "claim"})]
    }


def test_selector_admits_reads_every_matcher() -> None:
    selector = Selector(
        "Fixture", "x_total", (("outcome", "=", "failed"), ("step", "!~", "skip.*"))
    )
    assert selector_admits(selector, {"outcome": "failed", "step": "sort"})
    assert not selector_admits(selector, {"outcome": "ok", "step": "sort"})
    assert not selector_admits(selector, {"outcome": "failed", "step": "skipped"})
    assert selector_admits(Selector("F", "x", (("step", "=~", "sort|brief"),)), {"step": "brief"})


def test_family_of_strips_the_sample_suffix() -> None:
    assert family_of("x_total") == "x"
    assert family_of("h_bucket") == "h"
    assert family_of("plain") == "plain"
