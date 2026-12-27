"""The stream holds the chips written beside the answer as their one owner (ADR-062, 2026-12-26).

Two things only the stream can do, read from its source because no unit test drives its
generator whole:

- its turn scope holds ``FollowupScope`` AFTER the tracker, so a call still running when the
  turn fails or is cancelled is closed before the tracker files (last in, first out);
- it settles the chips after it signalled the voice the answer's end (the wait never delays
  a spoken last sentence) and before it pops the run's extras (what it settles is archived
  and carried in ``done``).

Each rule is shown biting on a source that breaks it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SERVICE = Path(__file__).resolve().parents[5] / "src" / "domains" / "agents" / "api" / "service.py"


def _called(node: ast.AST) -> str:
    """The name a call expression calls (plain or attribute)."""
    if isinstance(node, ast.Await):
        node = node.value
    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def scope_after_tracker(source: str) -> bool:
    """Whether one ``async with`` holds ``tracker`` and then ``FollowupScope(...)``."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.AsyncWith):
            continue
        names = [
            (
                item.context_expr.id
                if isinstance(item.context_expr, ast.Name)
                else _called(item.context_expr)
            )
            for item in node.items
        ]
        if "tracker" in names and "FollowupScope" in names:
            return names.index("FollowupScope") > names.index("tracker")
    return False


def settled_between_voice_end_and_extras(source: str) -> bool:
    """Whether the stream signals the voice, then settles the chips, then pops its extras."""
    lines: dict[str, int] = {}
    for node in ast.walk(ast.parse(source)):
        name = _called(node)
        if name in {"close_input", "settle_followups", "pop_turn_extras"}:
            lines.setdefault(name, node.lineno)
    order = ("close_input", "settle_followups", "pop_turn_extras")
    return all(name in lines for name in order) and [lines[n] for n in order] == sorted(
        lines[n] for n in order
    )


def test_the_stream_scope_closes_the_chips_before_the_tracker_files() -> None:
    assert scope_after_tracker(SERVICE.read_text(encoding="utf-8"))


def test_the_stream_settles_the_chips_after_the_voice_and_before_its_extras() -> None:
    assert settled_between_voice_end_and_extras(SERVICE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "source",
    [
        "async def f():\n    async with (FollowupScope(r), tracker):\n        pass\n",
        "async def f():\n    async with (tracker, recorder):\n        pass\n",
    ],
    ids=["scope-before-tracker", "no-scope"],
)
def test_the_scope_rule_bites(source: str) -> None:
    assert not scope_after_tracker(source)


@pytest.mark.parametrize(
    "source",
    [
        "async def f():\n    v.close_input()\n    e = pop_turn_extras(r)\n"
        "    await settle_followups(r)\n",
        "async def f():\n    await settle_followups(r)\n    v.close_input()\n"
        "    e = pop_turn_extras(r)\n",
        "async def f():\n    v.close_input()\n    e = pop_turn_extras(r)\n",
    ],
    ids=["settled-after-extras", "settled-before-voice-end", "never-settled"],
)
def test_the_settle_rule_bites(source: str) -> None:
    assert not settled_between_voice_end_and_extras(source)
