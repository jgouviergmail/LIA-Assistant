"""A checkpoint history is pruned through ONE door (ADR-022 amendment 2026-12-23).

The saver's own ``aprune`` takes thread ids and nothing else: called directly it prunes
whatever it is handed, a runtime a turn is running on included, and the turn's overflow
replay then forks from a checkpoint that is gone. ``prune_idle_runtime`` is the door: it
proves, in the prune's own transaction, that the runtime is current and nothing runs on
it. This guard refuses a second caller.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_THE_DOOR = _SRC / "domains" / "conversations" / "checkpoint_pruning.py"


def prune_calls(source: str) -> list[int]:
    """The lines of ``source`` that call an ``aprune`` method.

    Args:
        source: A Python module.

    Returns:
        One line number per call, in order.
    """
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "aprune"
    ]


def test_the_guard_sees_a_direct_prune() -> None:
    assert prune_calls("async def f(saver):\n    await saver.aprune(['t'])\n") == [2]
    assert prune_calls("async def f(saver):\n    await saver.aput(c, k, m, v)\n") == []


def test_the_door_is_the_only_caller() -> None:
    callers = {
        path.relative_to(_SRC).as_posix()
        for path in sorted(_SRC.rglob("*.py"))
        if prune_calls(path.read_text(encoding="utf-8"))
    }

    assert callers == {_THE_DOOR.relative_to(_SRC).as_posix()}
