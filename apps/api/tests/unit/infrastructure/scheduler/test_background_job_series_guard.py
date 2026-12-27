"""Every job that files its errors is known to ``BackgroundJobFailing`` (ADR-119).

The alert divides a job's errors by its runs, per ``job_name``, over three hours and
over twenty-five. Three things can make it blind to one job without anything failing:

* the job's series is born with its first error, which ``increase()`` never counts —
  so every name is exported at zero from boot (``BACKGROUND_JOBS_FILING_ERRORS``);
* a new job files errors under a name nobody added to that vocabulary;
* a job counts its errors and never its runs, so the share has no denominator.

The names are read from the source, resolved through the module's own constants: a
list kept by hand beside the jobs is what drifts.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.core import constants
from src.infrastructure.observability import metrics
from tests._repo_paths import find_apps_api_root

SRC = find_apps_api_root() / "src"
ERRORS = "background_job_errors_total"
DURATIONS = "background_job_duration_seconds"

#: The proactive runner names its job after the task it carries: ``proactive_<task_type>``.
RUNNER = SRC / "infrastructure" / "proactive" / "runner.py"
PROACTIVE_PREFIX = "proactive_"


def _labels_calls(tree: ast.AST, metric: str) -> Iterator[ast.expr]:
    """The ``job_name`` expression of every ``<metric>.labels(job_name=…)`` call."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "labels"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == metric
        ):
            for keyword in node.keywords:
                if keyword.arg == "job_name":
                    yield keyword.value


def _assigned(tree: ast.AST, name: str) -> ast.expr | None:
    """What a name is assigned in a module, function bodies included."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
    return None


def resolve_job_name(tree: ast.AST, value: ast.expr) -> str | None:
    """The job name an expression stands for.

    Args:
        tree: The module the expression belongs to.
        value: The expression handed to ``.labels(job_name=…)``.

    Returns:
        The literal, or None when neither the module nor ``core.constants`` gives it.
    """
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.Name):
        assigned = _assigned(tree, value.id)
        if assigned is not None:
            return resolve_job_name(tree, assigned)
        constant = getattr(constants, value.id, None)
        return constant if isinstance(constant, str) else None
    return None


def _modules_filing(metric: str) -> dict[Path, ast.AST]:
    found: dict[Path, ast.AST] = {}
    for path in sorted(SRC.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if metric not in source:
            continue
        tree = ast.parse(source)
        if any(True for _ in _labels_calls(tree, metric)):
            found[path] = tree
    return found


def _proactive_names() -> set[str]:
    """``proactive_<task_type>`` for every proactive task the source declares."""
    names: set[str] = set()
    for path in sorted((SRC / "domains").rglob("proactive_task.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "task_type"
                and isinstance(node.value, ast.Constant)
            ):
                names.add(f"{PROACTIVE_PREFIX}{node.value.value}")
    return names


def _filed_names() -> set[str]:
    names = _proactive_names()
    unresolved: list[str] = []
    for path, tree in _modules_filing(ERRORS).items():
        if path == RUNNER:
            continue
        for value in _labels_calls(tree, ERRORS):
            name = resolve_job_name(tree, value)
            if name is None:
                unresolved.append(f"{path.relative_to(SRC).as_posix()}:{value.lineno}")
            else:
                names.add(name)
    assert not unresolved, (
        f"these job names cannot be read from the source: {unresolved}. Name the job with "
        "a literal or a constant of core/constants.py."
    )
    return names


def test_every_job_filing_an_error_is_in_the_vocabulary() -> None:
    """A name missing here has its first error after each restart read as nothing."""
    missing = _filed_names() - set(metrics.BACKGROUND_JOBS_FILING_ERRORS)
    assert not missing, (
        f"{sorted(missing)} file background_job_errors_total and are absent from "
        "BACKGROUND_JOBS_FILING_ERRORS (observability/metrics.py): BackgroundJobFailing would "
        "miss their first error."
    )


def test_the_vocabulary_names_no_job_that_files_nothing() -> None:
    """A name nobody files is a series at zero that reads as a healthy job."""
    stale = set(metrics.BACKGROUND_JOBS_FILING_ERRORS) - _filed_names()
    assert not stale, f"no job files these names any more: {sorted(stale)}"


def test_a_module_that_counts_its_errors_counts_its_runs() -> None:
    """The alert reads a share: errors without runs have no denominator."""
    without_runs = [
        path.relative_to(SRC).as_posix()
        for path, tree in _modules_filing(ERRORS).items()
        if not any(True for _ in _labels_calls(tree, DURATIONS))
    ]
    assert not without_runs, (
        f"{without_runs} count their errors and never observe background_job_duration_seconds: "
        "BackgroundJobFailing cannot say what share of their runs failed."
    )


@pytest.mark.parametrize("sample", [ERRORS, f"{DURATIONS}_count"])
def test_every_name_has_its_series_as_soon_as_the_metrics_are_imported(sample: str) -> None:
    """Both sides of the share exist before the first run."""
    metric = (
        metrics.background_job_errors_total
        if sample == ERRORS
        else metrics.background_job_duration_seconds
    )
    exported = {
        entry.labels["job_name"]
        for family in metric.collect()
        for entry in family.samples
        if entry.name == sample
    }
    assert set(metrics.BACKGROUND_JOBS_FILING_ERRORS) <= exported


# --------------------------------------------------------------------------------------
# The guard's own reading, proven on fixtures.
# --------------------------------------------------------------------------------------


def test_a_name_is_resolved_through_the_module_then_the_constants() -> None:
    tree = ast.parse(
        '_JOB = "nightly"\n'
        "background_job_errors_total.labels(job_name=_JOB).inc()\n"
        "background_job_errors_total.labels(job_name=SCHEDULER_JOB_TOKEN_REFRESH).inc()\n"
        'background_job_errors_total.labels(job_name="literal").inc()\n'
        "background_job_errors_total.labels(job_name=unknown).inc()\n"
    )
    assert [resolve_job_name(tree, value) for value in _labels_calls(tree, ERRORS)] == [
        "nightly",
        "token_refresh",
        "literal",
        None,
    ]
