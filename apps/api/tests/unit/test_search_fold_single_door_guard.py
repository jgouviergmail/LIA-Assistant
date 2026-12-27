"""A text is folded for a search in ONE module: ``src.core.sql_search``.

``unaccent()`` beside an ``ILIKE`` is three lines anyone writes, and two hand-written
copies of it were wrong when ADR-417 was amended (2026-12-24, measured on PostgreSQL):
the administration's autocomplete escaped nothing — ``_`` read as « any character » —
and its list escaped BEFORE the fold, which turns the full-width ``％`` into a wildcard
(``50％`` found « 500 euros »). The door folds what was typed, THEN escapes it; a second
fold written elsewhere is how the first ones drifted.

This guard refuses a call of ``unaccent`` anywhere else under ``src``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

_SRC = Path(__file__).resolve().parents[2] / "src"
_THE_DOOR = _SRC / "core" / "sql_search.py"
_FOLD = "unaccent"


def folds_written(source: str) -> list[str]:
    """Every call of the fold in ``source``, as source text.

    Args:
        source: A Python module.

    Returns:
        The calls: ``func.unaccent(…)``, a bare ``unaccent(…)``, or the function named
        to ``getattr(func, "unaccent")``.
    """
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        named = (
            called.attr
            if isinstance(called, ast.Attribute)
            else called.id if isinstance(called, ast.Name) else None
        )
        by_name = (
            named == "getattr"
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value == _FOLD
        )
        if named == _FOLD or by_name:
            found.append(ast.unparse(node))
    return found


class TestTheGuardSeesTheShapes:
    """A guard that matches nothing guards nothing."""

    @pytest.mark.parametrize(
        "snippet",
        [
            "func.unaccent(User.email).ilike(pattern)",
            "sa.func.unaccent(column)",
            "unaccent(column)",
            'getattr(func, "unaccent")(column)',
        ],
    )
    def test_each_forbidden_shape_is_seen(self, snippet: str) -> None:
        assert folds_written(snippet), snippet

    @pytest.mark.parametrize(
        "snippet",
        [
            # The door's own functions are how a module folds.
            "containing(User.email, query)",
            "holds(folded(said.c.content), word)",
            # A word in prose or in a name is no call.
            '"""Uses unaccent() on both sides."""',
            "unaccent_extension = 'installed'",
        ],
    )
    def test_what_is_no_fold_is_not_flagged(self, snippet: str) -> None:
        assert folds_written(snippet) == []


def test_no_module_folds_a_text_but_the_door() -> None:
    modules = [path for path in _SRC.rglob("*.py") if path != _THE_DOOR]
    assert len(modules) > 1000, "the guard lost its subject"
    assert folds_written(_THE_DOOR.read_text(encoding="utf-8")), "the door no longer folds"
    offenders = {
        str(path.relative_to(_SRC)): folds
        for path in modules
        if (folds := folds_written(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}, (
        "Fold a text for a search through src.core.sql_search (containing, "
        "containing_every_word, or folded + holds): a fold written by hand escaped "
        f"nothing, or escaped before the fold. Offenders: {offenders}"
    )
