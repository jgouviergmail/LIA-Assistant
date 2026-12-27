"""Every door of LIA's that writes the person's own labels or folders tells the inbox analysis.

The analysis keeps the listing of the person's labels an hour per mailbox (``labels_cache``,
2026-12-12): a writer that does not say so leaves a deleted label proposed for that hour. A cached
value has as many writers as what it is built from — found all, and held so: read on the AST, a
module of ``src`` calling a name that writes a mailbox's labels or folders also calls
``relabelled`` (``shared.inbox_moves``), unless it is declared below with the reason it writes no
mailbox of the person's. The clients themselves are the doors being called, never an act of their
own.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"

#: The names a mail client writes the person's labels or folders by.
WRITING_NAMES = frozenset(
    {
        "create_label",
        "update_label",
        "delete_label",
        "create_folder",
        "rename_folder",
        "delete_folder",
    }
)
_CLIENTS = "domains/connectors/clients/"
#: Modules calling one of those names on something that is no mailbox of the person's, each
#: with its reason.
NOT_THE_PERSONS_MAILBOX: dict[str, str] = {
    "domains/agents/tools/file_organize_tools.py": "Drive folders, not a mailbox.",
    "domains/lia_mailbox/disconnection.py": (
        "LIA's own mailbox, which the analysis never reads: the label naming this instance."
    ),
    "domains/workbench/files_organize.py": "Drive folders, not a mailbox.",
    "domains/workbench/files_router.py": "Calls the Drive door (files_organize).",
    "domains/workbench/mail_router.py": "Calls the Tools' doors (mail_folders), which tell.",
}


def _called(text: str) -> set[str]:
    called: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
            elif isinstance(node.func, ast.Name):
                called.add(node.func.id)
    return called


def writers_untold(sources: Mapping[str, str]) -> list[str]:
    """The modules writing a mailbox's labels or folders that never tell the analysis."""
    return sorted(
        path
        for path, text in sources.items()
        if not path.startswith(_CLIENTS)
        and path not in NOT_THE_PERSONS_MAILBOX
        and (called := _called(text)) & WRITING_NAMES
        and "relabelled" not in called
    )


def _tree() -> dict[str, str]:
    return {
        path.relative_to(SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in SRC.rglob("*.py")
    }


class TestTheGuardItself:
    def test_a_writer_that_never_tells_is_found(self) -> None:
        sources = {
            "domains/x/acts.py": "async def act(client):\n    await client.delete_label('L')\n",
            "domains/x/told.py": (
                "async def act(client, user):\n"
                "    await client.create_folder('F')\n"
                "    await note_inbox_moves(relabelled(user, client))\n"
            ),
        }

        assert writers_untold(sources) == ["domains/x/acts.py"]


class TestTheTree:
    def test_every_writer_of_labels_or_folders_tells_the_analysis(self) -> None:
        assert writers_untold(_tree()) == []

    def test_every_declared_exception_still_calls_a_writing_name(self) -> None:
        tree = _tree()
        stale = [
            path
            for path in NOT_THE_PERSONS_MAILBOX
            if path not in tree or not _called(tree[path]) & WRITING_NAMES
        ]

        assert stale == []
