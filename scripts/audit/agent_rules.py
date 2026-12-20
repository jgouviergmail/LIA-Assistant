#!/usr/bin/env python3
"""Where coding agents read their instructions in this repository: one declaration.

Why
---
``CLAUDE.md`` opens every session, so a pointer that matters to one area alone costs
every session; it grew by about 20 KB a month, every raise of its budget being a line
for one area. Such pointers belong in AREA RULES: path-scoped files that Claude Code
loads when a session reads, writes or edits a file their ``paths:`` cover, the
mechanism its documentation names for a rule that applies to scattered paths. Agents
other than Claude read ``AGENTS.md`` files alone, generated from their ``CLAUDE.md``.

Three instruments read this layout: the budget (``claude_md_budget.py``), the mirror
(``agents_mirror.py``) and the documentation audit (``doc_audit.py``). They read it
here, so a file is an instruction file, and a glob matches a path, in one way only.

Contract
--------
* :data:`PAIRS` declares each ``CLAUDE.md`` with the ``AGENTS.md`` generated from it;
  the first is the root pair, whose mirror also carries every area rule. A pair whose
  source is absent is skipped; a tracked ``CLAUDE.md`` it does not name is refused by
  the mirror, never left unmirrored.
* An area rule is a ``.md`` file under :data:`AREA_DIR`, at any depth. The rest of
  ``.claude/`` (hooks, settings, the owner's standing instructions) stays local.
* Its front matter declares ``paths:``, glob patterns relative to the repository
  root in Claude Code's syntax: ``**`` spans directories, ``{a,b}`` expands.
* Its body names code in backticks, never by a relative link: the mirror copies it
  into the root ``AGENTS.md``, where a link relative to its folder would break.
* Each of its list items names the code it governs, in a form
  :meth:`CodeIndex.named_by` reads: a path or its tail, a module or a directory, a
  member of a module, or a file at the repository root by its name.

Standard library only.
"""

from __future__ import annotations

import glob
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "AREA_DIR",
    "PAIRS",
    "AreaRule",
    "CodeIndex",
    "compile_patterns",
    "covers",
    "expand_braces",
    "is_area_rule",
    "parse_area_rule",
    "read_area_rules",
    "relative_links",
    "title_and_body",
]

#: Each ``CLAUDE.md`` with the ``AGENTS.md`` generated from it, from the repository
#: root. The first pair is the root one: its mirror also carries the area rules.
PAIRS: tuple[tuple[str, str], ...] = (
    ("CLAUDE.md", "AGENTS.md"),
    ("apps/web/CLAUDE.md", "apps/web/AGENTS.md"),
)

#: The versioned area rules. Everything else under ``.claude/`` is local.
AREA_DIR = ".claude/rules/areas"

#: A named file under these prefixes documents or tests code; it anchors no rule.
_NOT_CODE = ("docs/", "apps/api/tests/", "apps/web/tests/", "apps/web/e2e/")
_FRONT_MATTER = "---"
_TICK = re.compile(r"`([^`\n]+)`")
_RELATIVE_LINK = re.compile(r"\[[^\]]*\]\((?!https?://|mailto:|#)([^)\s]+)\)")
#: Every language the repository's code is written in: a stylesheet, a native shell's class or the
#: companion firmware's source is code a rule may govern, and a token naming it anchors the rule.
_FILE_SUFFIX = re.compile(
    r"\.(?:py|ts|tsx|js|mjs|json|md|txt|yaml|yml|sh|ps1|html|sql|toml|css|java|swift|c|h)$"
)
#: What follows a module in a token naming one of its members: ``send_sms`` in
#: ``sms/sending.send_sms``, ``load_profile`` in ``habits/consumption.py::load_profile``.
_MEMBER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BRACES = re.compile(r"\{([^{}]*)\}")


@dataclass(frozen=True)
class AreaRule:
    """One area rule file, read."""

    rel: str
    paths: tuple[str, ...]
    body: str
    body_line: int
    text: str


def is_area_rule(rel: str) -> bool:
    """True for a POSIX path, from the repository root, that names an area rule."""
    return rel.startswith(AREA_DIR + "/") and rel.endswith(".md")


def parse_area_rule(rel: str, text: str) -> AreaRule:
    """Read an area rule's ``paths:`` and body.

    Args:
        rel: Its POSIX path from the repository root.
        text: Its content.

    Returns:
        The rule; ``paths`` is empty when the file declares none.

    Raises:
        ValueError: If a front matter opens and never closes.
    """
    lines = text.split("\n")
    paths: list[str] = []
    body_start = 0
    if lines and lines[0].strip() == _FRONT_MATTER:
        closing = next((i for i in range(1, len(lines)) if lines[i].strip() == _FRONT_MATTER), None)
        if closing is None:
            raise ValueError(f"{rel}: its front matter opens and never closes")
        in_paths = False
        for line in lines[1:closing]:
            if not line.startswith((" ", "\t")):
                in_paths = line.strip() == "paths:"
                continue
            item = line.strip()
            if in_paths and item.startswith("- "):
                paths.append(item[2:].strip().strip("\"'"))
        body_start = closing + 1
    return AreaRule(rel, tuple(paths), "\n".join(lines[body_start:]), body_start + 1, text)


def read_area_rules(root: Path) -> list[AreaRule]:
    """Every area rule in the working copy, in path order."""
    base = root / AREA_DIR
    if not base.is_dir():
        return []
    return [
        parse_area_rule(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"))
        for path in sorted(base.rglob("*.md"))
    ]


def expand_braces(pattern: str) -> list[str]:
    """Expand ``{a,b}`` groups the way Claude Code does, innermost first."""
    match = _BRACES.search(pattern)
    if match is None:
        return [pattern]
    head, tail = pattern[: match.start()], pattern[match.end() :]
    return [
        expanded
        for option in match.group(1).split(",")
        for expanded in expand_braces(head + option + tail)
    ]


def compile_patterns(patterns: Iterable[str]) -> list[re.Pattern[str]]:
    """Compile ``paths:`` patterns; ``**`` spans directories and hidden names match."""
    return [
        re.compile(glob.translate(expanded, recursive=True, include_hidden=True, seps="/"))
        for pattern in patterns
        for expanded in expand_braces(pattern)
    ]


def covers(compiled: Iterable[re.Pattern[str]], path: str) -> bool:
    """True when one of the compiled patterns matches a POSIX path from the root."""
    return any(regex.match(path) for regex in compiled)


def relative_links(text: str) -> list[str]:
    """The targets of the Markdown links that are neither absolute nor anchors."""
    return _RELATIVE_LINK.findall(text)


def title_and_body(rule: AreaRule) -> tuple[str, str]:
    """Split a rule's body into its first ``# `` heading and the rest.

    Returns:
        The heading's text (the file's stem when there is none) and the body after it.
    """
    lines = rule.body.strip("\n").split("\n")
    if lines and lines[0].startswith("# "):
        return lines[0][2:].strip(), "\n".join(lines[1:]).strip("\n")
    return Path(rule.rel).stem, "\n".join(lines)


class CodeIndex:
    """Tracked code files, and which of them a backticked token names."""

    def __init__(self, files: Iterable[str]) -> None:
        """Index the code among ``files``: documentation and tests anchor nothing."""
        self.files = tuple(sorted(f for f in files if not f.startswith(_NOT_CODE)))
        by_name: dict[str, list[str]] = {}
        for path in self.files:
            by_name.setdefault(path.rsplit("/", 1)[-1], []).append(path)
        self._by_name = by_name
        # A file at the root has no tail to tell it from a guess, so its own name names
        # it; the root's Markdown is documentation, like ``docs/``.
        self._root_files = frozenset(
            path for path in self.files if "/" not in path and not path.endswith(".md")
        )

    def named_by(self, text: str) -> set[str]:
        """The code files the backticked tokens of ``text`` name.

        A token names a file when it is that file's path or a tail of it
        (``domains/voice/spoken.py``, ``web/Dockerfile.prod``), a module or directory a
        file sits in (``connectors/instance_search``), or a member of a module
        (``sms/sending.send_sms``, ``habits/consumption.py::load_profile``). A bare file
        name is ambiguous and names nothing, unless it is a file at the repository root
        (``docker-compose.dev.yml``).
        """
        found: set[str] = set()
        for token in _TICK.findall(text):
            found |= self._resolve(token.strip().rstrip("/"))
        return found

    def _resolve(self, name: str) -> set[str]:
        """The files one token names: as written, else as the module of a member."""
        if "/" not in name:
            return {name} if name in self._root_files else set()
        if name.startswith(("/", ".")) or any(c in name for c in " {*"):
            return set()
        for spelling in _module_spellings(name):
            named = self._path_or_module(spelling)
            if named:
                return named
        return set()

    def _path_or_module(self, name: str) -> set[str]:
        """The file a path or its tail names, else the files a module or directory holds."""
        exact = {
            path
            for path in self._by_name.get(name.rsplit("/", 1)[-1], ())
            if path == name or path.endswith("/" + name)
        }
        if exact or _FILE_SUFFIX.search(name):
            return exact
        needle = "/" + name
        return {
            path for path in self.files if needle + "/" in "/" + path or needle + "." in "/" + path
        }


def _module_spellings(name: str) -> list[str]:
    """A token, then the module of the member it names after that module.

    ``sms/sending.send_sms`` gives ``sms/sending``, ``habits/consumption.py::load`` gives
    ``habits/consumption.py``; a file's own suffix is never read as a member.
    """
    spellings = [name]
    module = name.split("::", 1)[0]
    if module != name:
        spellings.append(module)
    head, _, member = module.rpartition(".")
    if "/" in head and _MEMBER.match(member) and not _FILE_SUFFIX.search(module):
        spellings.append(head)
    return spellings
