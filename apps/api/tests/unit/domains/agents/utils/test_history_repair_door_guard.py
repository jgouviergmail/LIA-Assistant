"""A history repair is counted and said through ONE door.

``langgraph_history_repairs_total`` and the ``history_repaired`` debug verdict are two
readings of one fact: a checkpointed message was mended because a provider would refuse
the history it is in. Measured on 2026-12-22: the verdict was noted by a pairing helper
nothing called, while the four sites of the turn-start repair wrote the counter directly.
Production counted three repairs in the seven days Prometheus keeps, and nothing could
tell the debug panel of any (ADR-107 amendment 2026-12-23).

So the counter has one writer and the verdict one producer, the same function:
``message_filters.record_history_repair``. This guard reads syntax trees, never names in
text, and is proven on sources that break the rule.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

_SRC = Path(__file__).resolve().parents[5] / "src"
_DOOR_MODULE = _SRC / "domains" / "agents" / "utils" / "message_filters.py"
_DOOR = "record_history_repair"
_COUNTER = "langgraph_history_repairs_total"
_VERDICT = "history_repaired"
_NOTE = "note_verdict"


def _notes_the_repair_verdict(node: ast.Call) -> bool:
    """Whether a call is ``note_verdict("history_repaired", …)``, however it is reached."""
    called = node.func
    name = (
        called.id
        if isinstance(called, ast.Name)
        else called.attr if isinstance(called, ast.Attribute) else None
    )
    if name != _NOTE:
        return False
    kind = (
        node.args[0]
        if node.args
        else next((keyword.value for keyword in node.keywords if keyword.arg == "kind"), None)
    )
    return isinstance(kind, ast.Constant) and kind.value == _VERDICT


def _touches(node: ast.AST, *, door_module: bool) -> str | None:
    """What ``node`` does to the counter or the verdict, or None when it does neither."""
    if isinstance(node, ast.ImportFrom):
        for alias in node.names:
            if alias.name == _COUNTER and (not door_module or alias.asname is not None):
                return f"imports the counter: {ast.unparse(node)}"
        return None
    if isinstance(node, ast.Name) and node.id == _COUNTER and isinstance(node.ctx, ast.Load):
        return "reads the counter"
    if isinstance(node, ast.Attribute) and node.attr == _COUNTER:
        return f"reads the counter: {ast.unparse(node)}"
    if isinstance(node, ast.Call) and _notes_the_repair_verdict(node):
        return f"notes the verdict: {ast.unparse(node)}"
    return None


def door_readings(source: str, *, door_module: bool) -> tuple[list[str], list[str]]:
    """What a module does to the repair counter and verdict, inside and outside the door.

    Args:
        source: A Python module.
        door_module: Whether ``source`` is the module allowed to define the door.

    Returns:
        ``(inside, outside)``: the touches made in the body of the door function, and
        every other one. Outside the door module everything is outside.
    """
    tree = ast.parse(source)
    in_door: set[int] = set()
    if door_module:
        for statement in tree.body:
            if isinstance(statement, ast.FunctionDef) and statement.name == _DOOR:
                in_door = {id(node) for node in ast.walk(statement)}
    inside: list[str] = []
    outside: list[str] = []
    for node in ast.walk(tree):
        touch = _touches(node, door_module=door_module)
        if touch is not None:
            (inside if id(node) in in_door else outside).append(touch)
    return inside, outside


_A_DOOR = f"""
from src.core.turn_verdicts import note_verdict
from src.infrastructure.observability.metrics_langgraph import {_COUNTER}

def {_DOOR}(shape, action):
    {_COUNTER}.labels(shape=shape, action=action).inc()
    note_verdict("{_VERDICT}", f"{{shape}}:{{action}}")
"""


class TestTheGuardSeesTheShapes:
    """A guard that matches nothing guards nothing."""

    @pytest.mark.parametrize(
        "snippet",
        [
            f"from src.infrastructure.observability.metrics_langgraph import {_COUNTER}",
            f"from src.infrastructure.observability.metrics_langgraph import {_COUNTER} as repairs",
            f'{_COUNTER}.labels(shape="tool_calls", action="removal").inc()',
            f'metrics_langgraph.{_COUNTER}.labels(shape="call_block", action="removal").inc()',
            f'note_verdict("{_VERDICT}", "tool_calls:removal")',
            f'turn_verdicts.note_verdict("{_VERDICT}")',
            f'note_verdict(kind="{_VERDICT}", detail="call_block:replacement")',
        ],
    )
    def test_each_second_door_is_seen_in_any_other_module(self, snippet: str) -> None:
        inside, outside = door_readings(snippet, door_module=False)

        assert inside == [] and len(outside) == 1

    @pytest.mark.parametrize(
        "snippet",
        [
            'note_verdict("parameter_clamped", "limit.max")',
            'record_history_repair("tool_calls", "removal")',
            f'"""The counter {_COUNTER} is written by the door alone."""',
            f'names = ["{_COUNTER}", "{_VERDICT}"]',
        ],
    )
    def test_what_is_no_second_door_is_not_flagged(self, snippet: str) -> None:
        assert door_readings(snippet, door_module=False) == ([], [])

    def test_the_door_itself_counts_and_says_and_is_not_flagged(self) -> None:
        inside, outside = door_readings(_A_DOOR, door_module=True)

        assert sorted(touch.split(":")[0] for touch in inside) == [
            "notes the verdict",
            "reads the counter",
        ]
        assert outside == []

    def test_a_second_writer_beside_the_door_is_seen_in_the_door_module(self) -> None:
        beside = _A_DOOR + f'\ndef other():\n    {_COUNTER}.labels(shape="x", action="y").inc()\n'

        assert door_readings(beside, door_module=True)[1] == ["reads the counter"]

    def test_the_door_module_may_not_rename_the_counter(self) -> None:
        aliased = _A_DOOR.replace(f"import {_COUNTER}", f"import {_COUNTER} as repairs")

        assert len(door_readings(aliased, door_module=True)[1]) == 1

    def test_the_same_function_name_elsewhere_is_no_door(self) -> None:
        """Only the declared module holds the door: a namesake cannot write the counter."""
        assert len(door_readings(_A_DOOR, door_module=False)[1]) == 3


def test_the_door_exists_and_does_both() -> None:
    inside, _ = door_readings(_DOOR_MODULE.read_text(encoding="utf-8"), door_module=True)

    assert sorted(touch.split(":")[0] for touch in inside) == [
        "notes the verdict",
        "reads the counter",
    ], f"{_DOOR} must count the repair and note the verdict, once each: {inside}"


def test_the_counter_has_one_writer_and_the_verdict_one_producer() -> None:
    modules = list(_SRC.rglob("*.py"))
    assert len(modules) > 1000, "the guard lost its subject"
    offenders = {
        str(path.relative_to(_SRC)): outside
        for path in modules
        if (
            outside := door_readings(
                path.read_text(encoding="utf-8"), door_module=path == _DOOR_MODULE
            )[1]
        )
    }
    assert offenders == {}, (
        "A history repair is counted and said through "
        "src.domains.agents.utils.message_filters.record_history_repair alone: a repair "
        "counted beside it is never told to the debug panel, and one said beside it is "
        f"never counted. Offenders: {offenders}"
    )
