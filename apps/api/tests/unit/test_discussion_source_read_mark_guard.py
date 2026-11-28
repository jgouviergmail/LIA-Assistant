"""Every native discussion source marks the read it makes, or says why it need not.

A proactive discussion's read is filed in the consultation register by the gateway, and
only when the read's budget says a source was OPENED (``proactive_discussions/
consultations.record_read`` reads ``budget.opened``). A connector's client claims each
physical call from that budget and so opens it by itself; a NATIVE source — one that reads
LIA's own tables — must say so by hand, through ``core.read_budget.mark_read_opened`` or
the shared page door that calls it (``shared/discussion_sql.native_discussion_page``).

One that forgot was declared, consented to, read on LIA's own initiative — and left no row:
the Focus and Theatre weeks, found 2026-11-25 (ADR-263 amendment). Nothing saw it, because
every declaration was true.

What this guard holds is a FLOOR, read from each source module's AST: the module CALLS a
marking door. It does not prove every path through it marks — that stays each source's own
behavioural test (``tests/unit/infrastructure/proactive/test_private_session_discussion.py``
is the model: opened on used, empty and unavailable; not on a switched-off workspace).
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from src.infrastructure.proactive.discussion_sources import discussion_readers

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[2] / "src"
#: The two doors that mark a native read opened.
MARKS = frozenset({"mark_read_opened", "native_discussion_page"})

#: Source modules that never mark by hand, and why their reads are filed all the same.
CLAIMED_BY_THE_CLIENT: dict[str, str] = {
    "domains/connectors/discussion_sources.py": (
        "Calendar, mail, contacts and tasks are read through the person's connector client, "
        "whose transport claims every physical request from the read's budget and opens it."
    ),
    "domains/connectors/discussion_weather.py": (
        "The weather is read through the instance's or the person's weather client, whose "
        "transport claims every physical request from the read's budget and opens it."
    ),
}


def _marks(source: str) -> bool:
    """Whether a module CALLS a marking door — a mention or an import is not a call."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            called = node.func
            name = (
                called.id
                if isinstance(called, ast.Name)
                else called.attr if isinstance(called, ast.Attribute) else None
            )
            if name in MARKS:
                return True
    return False


def _source_modules() -> dict[str, str]:
    """Each registered source's module, relative to ``src``, and its text."""
    modules: dict[str, str] = {}
    for reader in discussion_readers().values():
        path = Path(inspect.getfile(type(reader))).resolve()
        modules[path.relative_to(SRC).as_posix()] = path.read_text(encoding="utf-8")
    return modules


def test_a_mark_is_a_call_never_a_mention() -> None:
    """The guard on a fixture: it refuses a module that only names the door."""
    forgot = '''
"""A native source: it must call mark_read_opened(owner) before reading rows."""
from src.core.read_budget import mark_read_opened

async def read(request):
    opener = mark_read_opened  # referenced, never called
    return await rows(request)
'''
    assert not _marks(forgot)
    assert _marks("mark_read_opened(request.owner_id)")
    assert _marks("page = await native_discussion_page(db, owner, statement)")
    # A mark handed to a reader as its callback is a call the reader makes.
    assert _marks("rows = await read(on_read=lambda: mark_read_opened(owner))")


def test_every_registered_source_is_looked_at() -> None:
    modules = _source_modules()
    assert len(modules) >= 10, "the registry emptied or moved: this guard would hold nothing"
    assert "infrastructure/proactive/private_session_discussion.py" in modules


def test_every_native_source_marks_its_read_or_is_declared() -> None:
    unmarked = {module for module, text in _source_modules().items() if not _marks(text)}
    declared = set(CLAIMED_BY_THE_CLIENT)
    assert unmarked - declared == set(), (
        "a native discussion source that never marks its read opened: it would be read "
        "and leave no row in the consultation register"
    )
    assert declared - unmarked == set(), "a declaration for a module that marks by hand"


@pytest.mark.parametrize("module", sorted(CLAIMED_BY_THE_CLIENT))
def test_every_source_that_does_not_mark_says_why(module: str) -> None:
    assert len(CLAIMED_BY_THE_CLIENT[module].split()) >= 12, "a reason, not a label"
