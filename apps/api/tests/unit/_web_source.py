"""Reading the web application's TypeScript as source, for the guards that hold it to the server.

TypeScript cannot import a Python vocabulary and its types are erased at run time, so the
backend reads the frontend file (``test_frontend_contract_guard.py`` set the pattern). These
are the few readings every such guard needs: the production modules, a text whose comments
no longer speak, and the bracket that closes another.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests._repo_paths import repo_root_or_skip

_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
_CONST_OBJECT = re.compile(
    r"\bconst\s+(\w+)\s*(?::[^=\n]+)?=\s*(?:z\s*\.\s*(?:object|strictObject)\(\s*)?\{"
)
_PAIRS = {"(": ")", "[": "]", "{": "}"}

#: One key of an object body with what it holds: ``key: value``, the key quoted or not.
KEY = re.compile(r"^(?:'([^']+)'|\"([^\"]+)\"|([A-Za-z_$][\w$]*))\s*:\s*(.+)$", re.S)


def web_modules() -> dict[str, str]:
    """Every production TypeScript module of the web application.

    Returns:
        Each module's text, by its path under ``apps/web/src``; tests are left out.
    """
    root = Path(repo_root_or_skip()) / "apps" / "web" / "src"
    if not root.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*.ts*"))
        if path.suffix in {".ts", ".tsx"}
        and "__tests__" not in path.parts
        and ".test." not in path.name
    }


def without_comments(text: str) -> str:
    """The text with its comments left out.

    Args:
        text: TypeScript source.

    Returns:
        The same source, shorter by its comments.
    """
    return _COMMENT.sub("", text)


def comments_blanked(text: str) -> str:
    """The text with every comment replaced by blanks of the same length.

    Offsets and line numbers stay those of the file, so a reader may search the result
    and report where it found something in the original.

    Args:
        text: TypeScript source.

    Returns:
        A text of the same length, in which no comment speaks.
    """
    return _COMMENT.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), text)


def closing(text: str, start: int) -> int:
    """Index of the bracket closing the one at ``start``.

    Quoted text and comments are skipped: a bracket written in a string closes nothing.

    Args:
        text: TypeScript source.
        start: Index of an opening ``(``, ``[`` or ``{``.

    Returns:
        The index of its closing bracket, or the last index when it never closes.
    """
    stack = [_PAIRS[text[start]]]
    index = start + 1
    while stack and index < len(text):
        char = text[index]
        if char in "'\"`":
            index = text.find(char, index + 1)
            index = len(text) if index == -1 else index
        elif text.startswith("//", index):
            index = text.find("\n", index)
            index = len(text) if index == -1 else index
        elif text.startswith("/*", index):
            index = text.find("*/", index)
            index = len(text) if index == -1 else index + 1
        elif char in _PAIRS:
            stack.append(_PAIRS[char])
        elif char == stack[-1]:
            stack.pop()
        index += 1
    return index - 1


def named_objects(text: str) -> dict[str, str]:
    """Each ``const`` of a module that is written as an object, with the body of that object.

    A plain object and a ``z.object({...})`` or ``z.strictObject({...})`` schema are read
    alike: what a spread, an extension or a named variant refers to.

    Args:
        text: TypeScript source, its comments blanked.

    Returns:
        What stands between the braces of each such object, by the name of its ``const``.
    """
    return {
        match.group(1): text[match.end() : closing(text, match.end() - 1)]
        for match in _CONST_OBJECT.finditer(text)
    }


def const_strings(text: str, name: str) -> tuple[str, ...] | None:
    """The strings one ``const NAME = …`` of a module holds, whatever their container.

    A string, a list of strings or a ``new Set(...)`` of them is read alike: the quoted
    strings of its initializer, in order.

    Args:
        text: TypeScript source, its comments blanked.
        name: The constant's name.

    Returns:
        Its strings, or None when the module declares no such constant.
    """
    found = re.search(rf"\bconst\s+{re.escape(name)}\b[^=\n]*=", text)
    if found is None:
        return None
    start = found.end()
    index = start
    while index < len(text) and text[index] != ";":
        if text[index] in "'\"`":
            closed = text.find(text[index], index + 1)
            index = len(text) if closed == -1 else closed
        elif text[index] in _PAIRS:
            index = closing(text, index)
        index += 1
    initializer = text[start:index]
    return tuple(
        single or double
        for single, double in re.findall(r"'([^'\\]*)'|\"([^\"\\]*)\"", initializer)
    )


def entries(listing: str) -> list[str]:
    """The comma-separated entries of one list or object body, nested ones kept whole.

    Args:
        listing: What stands between the brackets of a list or an object, comment-free.

    Returns:
        Each entry, trimmed; empty ones (a trailing comma) are left out.
    """
    found: list[str] = []
    start = index = 0
    while index < len(listing):
        char = listing[index]
        if char in "'\"`":
            closed = listing.find(char, index + 1)
            index = len(listing) if closed == -1 else closed
        elif char in _PAIRS:
            index = closing(listing, index)
        elif char == ",":
            found.append(listing[start:index])
            start = index + 1
        index += 1
    found.append(listing[start:])
    return [entry.strip() for entry in found if entry.strip()]
