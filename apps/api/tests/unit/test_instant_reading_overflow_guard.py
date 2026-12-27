"""An instant too far away is refused like an unreadable one, never let through.

``datetime`` refuses in several ways. What is no date is a ``ValueError``; an instant the
calendar cannot hold — before the year 1 or after the year 9999, once moved to another zone or
built from a number — is an ``OverflowError``, and from a number an ``OSError`` as well
(measured 2026-12-25, Windows and Linux); neither is a ``ValueError``. A handler naming that
one alone says « an unreadable date is skipped » and lets the others out. That day, one line in
the body of a followed mail (``## 0001-01-01T00:00+05:00 …``) made every search that met its
thread fail (``rag_spaces/mail_provenance``), and other readers had the same hole beside some
forty that already named them.

The scan reads ``src``: a ``try`` or a ``suppress`` that names ``ValueError`` around a reading
able to meet such an instant names those refusals too. A net, not a proof: a date read under no
handler, or moved in a function the handler only calls, is not seen here.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

import pytest

SRC = Path(__file__).parents[2] / "src"

#: Builds an instant from a number: refused by either, whatever the platform.
_FROM_A_NUMBER = {"fromtimestamp", "utcfromtimestamp"}
#: Reads a date as written, which the calendar holds; moving it to another zone may not.
_READS = {"fromisoformat", "strptime", "parsedate_to_datetime"}
_MOVES = {"astimezone", "timestamp"}
#: Each refusal, by the names that receive it.
_RECEIVED_BY = {
    "OverflowError": {"OverflowError", "ArithmeticError", "Exception", "BaseException"},
    "OSError": {"OSError", "Exception", "BaseException"},
}


class _Guard(NamedTuple):
    """A ``try`` or a ``suppress``: its line, the statements it covers, what it receives."""

    line: int
    covered: list[ast.stmt]
    received: set[str]


def _name(node: ast.expr | None) -> str:
    """The last word of a name (``errors.OverflowError``), or nothing."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _named(types: Sequence[ast.expr | None]) -> set[str]:
    """The exceptions a handler or a ``suppress`` names; a bare ``except`` names them all."""
    names: set[str] = set()
    for kind in types:
        if kind is None:
            names.add("BaseException")
        elif isinstance(kind, ast.Tuple):
            names |= _named(kind.elts)
        else:
            names.add(_name(kind))
    return names


def _guard_of(node: ast.AST) -> _Guard | None:
    """The node read as a guard, or None for any other statement."""
    if isinstance(node, ast.Try):
        return _Guard(node.lineno, node.body, _named([handler.type for handler in node.handlers]))
    if isinstance(node, ast.With):
        for item in node.items:
            call = item.context_expr
            if isinstance(call, ast.Call) and _name(call.func) == "suppress":
                return _Guard(node.lineno, node.body, _named(call.args))
    return None


def _calls(nodes: Sequence[ast.AST]) -> Iterator[str]:
    """What these nodes call, past the statements a narrower guard already answers for."""
    for node in nodes:
        if isinstance(node, ast.Call):
            yield _name(node.func)
        inner = _guard_of(node)
        answered = inner.covered if inner is not None and "ValueError" in inner.received else []
        yield from _calls([child for child in ast.iter_child_nodes(node) if child not in answered])


def _let_out(guard: _Guard) -> list[str]:
    """The refusals of a far instant its statements can give and it does not receive."""
    called = set(_calls(guard.covered))
    refusals: list[str] = []
    if called & _FROM_A_NUMBER:
        refusals = ["OverflowError", "OSError"]
    elif called & _READS and called & _MOVES:
        refusals = ["OverflowError"]
    return [refusal for refusal in refusals if not guard.received & _RECEIVED_BY[refusal]]


def _holes(source: str) -> list[tuple[int, list[str]]]:
    """The lines where a reader names ``ValueError`` and lets a far instant's refusal out."""
    if not any(reading in source for reading in _FROM_A_NUMBER | _READS):
        return []
    guards = (_guard_of(node) for node in ast.walk(ast.parse(source)))
    found = (
        (guard, _let_out(guard)) for guard in guards if guard and "ValueError" in guard.received
    )
    return [(guard.line, missing) for guard, missing in found if missing]


@pytest.mark.parametrize(
    ("covered", "handler", "missing"),
    [
        (
            "x = datetime.fromisoformat(t).astimezone(UTC)",
            "except ValueError:",
            ["OverflowError"],
        ),
        (
            "x = parsedate_to_datetime(t).astimezone(UTC)",
            "except (TypeError, ValueError):",
            ["OverflowError"],
        ),
        (
            "x = datetime.fromtimestamp(n, tz=UTC)",
            "except TypeError, ValueError:",
            ["OverflowError", "OSError"],
        ),
        ("x = datetime.fromtimestamp(n)", "except ValueError, OSError:", ["OverflowError"]),
        ("x = datetime.fromtimestamp(n)", "except ValueError, OverflowError, OSError:", []),
        ("x = datetime.fromtimestamp(n)", "except Exception:", []),
        # A date read and left as written is held by the calendar it was written in.
        ("x = datetime.fromisoformat(t)", "except ValueError:", []),
        # This handler never said an unreadable date is skipped.
        ("x = datetime.fromtimestamp(n)", "except KeyError:", []),
    ],
)
def test_the_scan_names_what_a_handler_lets_out(
    covered: str, handler: str, missing: list[str]
) -> None:
    source = f"try:\n    {covered}\n{handler}\n    x = None\n"
    assert _holes(source) == ([(1, missing)] if missing else [])


def test_the_scan_reads_a_suppress() -> None:
    source = "with suppress(OSError, ValueError):\n    x = datetime.fromtimestamp(n)\n"
    assert _holes(source) == [(1, ["OverflowError"])]


@pytest.mark.parametrize(
    ("inner_body", "inner_handler", "holes"),
    [
        # The inner guard answers for the reading it covers.
        ("x = datetime.fromtimestamp(n)", "x = None", []),
        # A reading in its handler is covered by the outer one alone.
        ("x = int(t)", "x = datetime.fromtimestamp(n)", [(1, ["OverflowError", "OSError"])]),
    ],
)
def test_each_reading_is_asked_of_the_guard_that_covers_it(
    inner_body: str, inner_handler: str, holes: list[tuple[int, list[str]]]
) -> None:
    source = (
        f"try:\n    try:\n        {inner_body}\n"
        f"    except ValueError, OverflowError, OSError:\n        {inner_handler}\n"
        "except ValueError:\n    x = 0\n"
    )
    assert _holes(source) == holes


def test_a_reader_that_skips_an_unreadable_date_skips_one_too_far_away() -> None:
    holes = [
        f"{path.relative_to(SRC.parent).as_posix()}:{line} lets out {', '.join(missing)}"
        for path in sorted(SRC.rglob("*.py"))
        for line, missing in _holes(path.read_text(encoding="utf-8"))
    ]
    assert not holes, (
        "these readers skip an unreadable date (ValueError) and let an instant the calendar "
        "cannot hold break them: name its refusals too.\n" + "\n".join(holes)
    )
