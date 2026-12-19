"""``--list`` and ``--only`` of the hygiene tool name a check without running any.

Measured 2026-12-14: ``check_code_hygiene.py --only alembic_head`` took 25 s for a
0.3 s check, because the selection instantiated every registered check
(``c().name``) — each one a scan of the repository — only to read its name. The
name lives in ONE place, the literal of the check's ``CheckResult(...)``, and the
CLI now reads it statically.
"""

from __future__ import annotations

import functools
import importlib.util
import sys
from collections.abc import Callable
from types import ModuleType

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

TOOL_PATH = repo_root_or_skip() / "scripts" / "audit" / "check_code_hygiene.py"


def _load_tool() -> ModuleType:
    if not TOOL_PATH.exists():
        pytest.skip("guard needs the full repository checkout (scripts/audit).")
    spec = importlib.util.spec_from_file_location("check_code_hygiene_cli", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve their module through sys.modules at class creation.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _tripwire(tool: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Swap every registered check for a spy keeping its name; return the calls."""
    called: list[str] = []

    def spy(check: Callable[[], object]) -> Callable[[], object]:
        @functools.wraps(check)
        def run() -> object:
            called.append(check.__name__)
            return tool.CheckResult("spy", "spy")

        return run

    monkeypatch.setattr(tool, "CHECKS", tuple(spy(check) for check in tool.CHECKS))
    return called


def test_list_names_every_check_and_runs_none(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _load_tool()
    called = _tripwire(tool, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["check_code_hygiene.py", "--list"])

    assert tool.main() == 0

    assert called == []
    listed = capsys.readouterr().out.split()
    assert len(listed) == len(tool.CHECKS)
    assert {"bak_files", "sync_store", "alembic_head"} <= set(listed)


def test_only_runs_the_named_check_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _load_tool()
    called = _tripwire(tool, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["check_code_hygiene.py", "--only", "alembic_head"])

    tool.main()

    assert called == ["check_alembic_single_head"]


def test_an_unknown_name_is_refused_before_any_check_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = _load_tool()
    called = _tripwire(tool, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["check_code_hygiene.py", "--only", "no_such_check"])

    assert tool.main() == 2
    assert called == []


def test_every_check_declares_one_unique_literal_name() -> None:
    tool = _load_tool()

    names = tool._declared_names()

    assert len(names) == len(tool.CHECKS)
    assert all(isinstance(name, str) and name for name in names)
