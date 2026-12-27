"""Every correction the debug panel can name is noted somewhere, and named on the panel.

``note_verdict`` drops a kind it does not know without a word: a correction is optional,
it must never fail a turn. So nothing at run time says that a kind is misspelt, nor that
a declared kind lost its last producer. On 2026-12-22 the only producer of
``history_repaired`` was a helper nothing called: the panel could not show that label,
and removing the helper alone would have left the member declared, translated in six
languages and produced by nothing, with no test holding a declared kind to a producer
(ADR-107 amendment 2026-12-23).

Three facts are held here, read from syntax trees: a kind is written as a literal, a
literal kind is a declared one, and every declared kind has a producer. A fourth holds
the other end: each kind has its label in the English locale, to which the six-locale
parity gate (``scripts/i18n/validate_translations.py``) holds the other five.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from src.core.turn_verdicts import VERDICT_KINDS
from tests._repo_paths import repo_root_or_skip

pytestmark = [pytest.mark.unit]

_SRC = Path(__file__).resolve().parents[3] / "src"
_NOTE = "note_verdict"


def noted_kinds(source: str) -> tuple[list[str], list[str]]:
    """The kinds a module notes, and the ``note_verdict`` calls whose kind is no literal.

    Args:
        source: A Python module.

    Returns:
        ``(kinds, unreadable)``: each literal kind passed to ``note_verdict``, in source
        order, and the source text of every call that passes anything else.
    """
    kinds: list[str] = []
    unreadable: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        name = (
            called.id
            if isinstance(called, ast.Name)
            else called.attr if isinstance(called, ast.Attribute) else None
        )
        if name != _NOTE:
            continue
        kind = (
            node.args[0]
            if node.args
            else next((keyword.value for keyword in node.keywords if keyword.arg == "kind"), None)
        )
        if isinstance(kind, ast.Constant) and isinstance(kind.value, str):
            kinds.append(kind.value)
        else:
            unreadable.append(ast.unparse(node))
    return kinds, unreadable


def _noted_in_src() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Every kind noted under ``src``, by module, and every call no reader can check."""
    modules = list(_SRC.rglob("*.py"))
    assert len(modules) > 1000, "the guard lost its subject"
    kinds_by_module: dict[str, list[str]] = {}
    unreadable_by_module: dict[str, list[str]] = {}
    for path in modules:
        kinds, unreadable = noted_kinds(path.read_text(encoding="utf-8"))
        if kinds:
            kinds_by_module[str(path.relative_to(_SRC))] = kinds
        if unreadable:
            unreadable_by_module[str(path.relative_to(_SRC))] = unreadable
    return kinds_by_module, unreadable_by_module


def _panel_labels() -> Mapping[str, object]:
    """The panel's phase labels, as the English locale declares them."""
    path = Path(repo_root_or_skip()) / "apps" / "web" / "locales" / "en" / "translation.json"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    locale = json.loads(path.read_text(encoding="utf-8"))
    phases = locale["chat"]["debug_panel"]["observation"]["phases"]
    assert isinstance(phases, dict)
    return phases


class TestTheGuardSeesTheShapes:
    """A guard that matches nothing guards nothing."""

    @pytest.mark.parametrize(
        ("snippet", "kind"),
        [
            ('note_verdict("quota_refused", layer[:40])', "quota_refused"),
            ('turn_verdicts.note_verdict("output_truncated")', "output_truncated"),
            (
                'note_verdict(kind="history_repaired", detail="call_block:removal")',
                "history_repaired",
            ),
            ('note_verdict("history_repared")', "history_repared"),
        ],
    )
    def test_a_literal_kind_is_read_however_the_call_is_written(
        self, snippet: str, kind: str
    ) -> None:
        assert noted_kinds(snippet) == ([kind], [])

    @pytest.mark.parametrize(
        "snippet",
        [
            'note_verdict(kind, "limit.max")',
            'note_verdict(KIND_BY_REASON[reason], "x")',
            'note_verdict(f"{family}_refused")',
            "note_verdict(detail='x')",
        ],
    )
    def test_a_kind_no_reader_can_check_is_named(self, snippet: str) -> None:
        kinds, unreadable = noted_kinds(snippet)

        assert kinds == [] and len(unreadable) == 1

    def test_another_call_is_not_a_note(self) -> None:
        assert noted_kinds('observe("snapshot", "history_repaired", lambda: {})') == ([], [])


def test_every_kind_is_written_as_a_literal() -> None:
    _, unreadable = _noted_in_src()

    assert unreadable == {}, (
        "note_verdict drops an unknown kind in silence, so a kind is checked where it is "
        f"written: pass it as a string literal. Unreadable calls: {unreadable}"
    )


def test_every_noted_kind_is_declared() -> None:
    kinds_by_module, _ = _noted_in_src()
    undeclared = {
        module: sorted(set(kinds) - VERDICT_KINDS)
        for module, kinds in kinds_by_module.items()
        if set(kinds) - VERDICT_KINDS
    }

    assert undeclared == {}, (
        "A kind note_verdict does not know is dropped in silence and never reaches the "
        f"debug panel: declare it in core.turn_verdicts.VERDICT_KINDS. Undeclared: {undeclared}"
    )


def test_every_declared_kind_has_a_producer() -> None:
    kinds_by_module, _ = _noted_in_src()
    noted = {kind for kinds in kinds_by_module.values() for kind in kinds}

    assert sorted(VERDICT_KINDS - noted) == [], (
        "A declared kind nothing notes is a label the debug panel can never show: give "
        "it a producer or retire it with its six translations."
    )


def test_every_declared_kind_is_named_on_the_debug_panel() -> None:
    labels = _panel_labels()

    assert sorted(kind for kind in VERDICT_KINDS if kind not in labels) == [], (
        "Label these kinds in the six apps/web/locales/*/translation.json "
        "(chat.debug_panel.observation.phases)."
    )
