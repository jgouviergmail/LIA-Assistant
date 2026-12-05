"""CI guard: the runbook index says which alert can fire, and it is the rule file's (ADR-119).

On 2026-12-04 the hand-written « Alert → Runbook » table of ``docs/runbooks/README.md``
held twenty names: nine alerts of the core, eleven names no loaded rule carried, and none
of the forty-two other alerts that could page. The table is now rendered
from ``alerts-core.yml`` by ``scripts/observability/runbook_index.py``; this guard holds
the render, and holds that a runbook no rule points at says so at its head.

The last three tests prove the check on failing fixtures: a guard that runs for no case
guards nothing.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
SCRIPT = REPO_ROOT / "scripts" / "observability" / "runbook_index.py"


@pytest.fixture
def index() -> ModuleType:
    """The index module, loaded fresh so a test may point it at its own files."""
    spec = importlib.util.spec_from_file_location("runbook_index_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def copy(index: ModuleType, tmp_path: Path) -> ModuleType:
    """The index module reading a COPY of the index and of the runbooks."""
    runbooks = tmp_path / "alerts"
    shutil.copytree(index.RUNBOOKS, runbooks)
    readme = tmp_path / "README.md"
    shutil.copy2(index.INDEX, readme)
    index.RUNBOOKS = runbooks
    index.INDEX = readme
    return index


def test_the_index_is_the_rule_file_s_and_every_guide_says_what_it_is(
    index: ModuleType,
) -> None:
    assert index.findings() == []


def test_the_index_lists_every_alert_once(index: ModuleType) -> None:
    alerts = index.alerts()
    names = [alert["alert"] for alert in alerts]
    assert len(names) == len(set(names))
    rendered = index.render()
    assert all(f"| **{name}** |" in rendered for name in names)
    # Anti-vacuity: the rule file is read, not an empty list agreed with.
    assert len(names) >= 50


def test_an_index_that_lost_an_alert_is_found(copy: ModuleType) -> None:
    text = copy.INDEX.read_text(encoding="utf-8")
    victim = copy.alerts()[0]["alert"]
    lines = [line for line in text.splitlines() if f"| **{victim}** |" not in line]
    copy.INDEX.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert any("is not the rule file's" in problem for problem in copy.findings())
    assert copy.fix() is True
    assert copy.findings() == []


def test_a_runbook_no_rule_points_at_must_say_so(copy: ModuleType) -> None:
    (copy.RUNBOOKS / "AlertNobodyFires.md").write_text(
        "# AlertNobodyFires - Runbook\n\n**Severity**: Critical\n", encoding="utf-8"
    )

    problems = copy.findings()

    assert any(problem.startswith("AlertNobodyFires.md: no rule points at") for problem in problems)


def test_a_runbook_a_rule_points_at_never_claims_to_be_unwatched(
    copy: ModuleType,
) -> None:
    alert = copy.alerts()[0]
    page = copy.RUNBOOKS / f"{copy.runbook_of(alert)}.md"
    text = page.read_text(encoding="utf-8")
    title, _, rest = text.partition("\n")
    page.write_text(f"{title}\n\n> {copy.NO_ALERT_NOTICE}\n{rest}", encoding="utf-8")

    assert any("says no alert carries its name" in problem for problem in copy.findings())
