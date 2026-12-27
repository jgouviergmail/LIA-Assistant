"""The resident's door is installed by the boot under its flag, and withdrawn at shutdown.

A wiring guard read from the syntax: the two startup modules are shared by many features,
and a door that is no longer installed is silent until a session asks for it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_STARTUP = Path(__file__).resolve().parents[4] / "src" / "infrastructure" / "startup"


def _calls(tree: ast.AST, name: str) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name
    ]


def _reads_the_flag(test: ast.expr) -> bool:
    return (
        isinstance(test, ast.Attribute)
        and test.attr == "resident_enabled"
        and isinstance(test.value, ast.Name)
        and test.value.id == "settings"
    )


def test_the_boot_installs_the_door_only_where_the_deployment_allows_it() -> None:
    tree = ast.parse((_STARTUP / "agents.py").read_text(encoding="utf-8"))

    installs = _calls(tree, "configure_resident_gateway")
    assert len(installs) == 1, "the door is installed in exactly one place"
    (argument,) = installs[0].args
    assert isinstance(argument, ast.Call) and isinstance(argument.func, ast.Name)
    assert argument.func.id == "build_resident_gateway"
    guarded = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and _reads_the_flag(node.test)
        and any(inner is installs[0] for inner in ast.walk(node))
    ]
    assert guarded, "the installation is not under `if settings.resident_enabled`"


def test_the_shutdown_withdraws_the_door() -> None:
    tree = ast.parse((_STARTUP / "shutdown.py").read_text(encoding="utf-8"))

    withdrawals = _calls(tree, "configure_resident_gateway")
    assert len(withdrawals) == 1
    (argument,) = withdrawals[0].args
    assert isinstance(argument, ast.Constant) and argument.value is None


def test_the_guard_sees_an_installation_outside_the_flag() -> None:
    # Proven on a failing fixture: the same call, unguarded, is not accepted.
    tree = ast.parse("configure_resident_gateway(build_resident_gateway())\n")

    (install,) = _calls(tree, "configure_resident_gateway")
    assert not [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and _reads_the_flag(node.test)
        and any(inner is install for inner in ast.walk(node))
    ]
