#!/usr/bin/env python3
"""``apps/web/tsconfig.json`` names no Next.js dist dir but ``.next``.

Why
---
``next build`` keeps the type-definition globs of the dist dir it builds into in the
``include`` of the configuration it reads: ``<distDir>/types/**/*.ts`` and
``<distDir>/dev/types/**/*.ts``, appended when missing and written back into the tracked
file (``getTypeDefinitionGlobPatterns`` and ``writeConfigurationDefaults`` under
``next/dist/lib/typescript/``, read on Next 16.4.5). The hermetic E2E proof server
builds into ``NEXT_DIST_DIR=.next-e2e`` (``apps/web/e2e/README.md``), so every local
proof left two ``.next-e2e`` lines in the working copy, and a commit made after it
carried them. They outlive the directory they name: the list once held dead
``.next-e2e-md`` and ``.next-e2e-cap`` entries, and the v6.1.0 release had to take two
``.next-e2e`` ones out by hand before staging (2026-12-03). Since 2026-12-19 Next reads
``apps/web/tsconfig.build.json`` (``typescript.tsconfigPath``), which extends this file,
and ``writeConfigurationDefaults`` writes nothing into a configuration that extends
another (read on Next 16.5.2): a build no longer appends here. The guard stays the net
for a hand edit, or for a build pointed back at this file.

Contract
--------
An ``include`` entry whose first path segment is a Next dist dir — a name starting with
``.next``, the convention of the dist dirs ``apps/web/.gitignore`` ignores
(``/.next-*/``) — names ``.next`` itself, the dist dir ``next.config.ts`` falls back to
in production and CI. Nothing else is judged: Next writes nothing else that depends on
the dist dir.

``--staged`` judges the file the git index holds, for the pre-commit hook: a commit
carries the index, not the working copy. It never writes; the repair is to delete the
lines the build appended.

Usage (from the repo root):
    python scripts/audit/tsconfig_dist_dirs.py [REPO_ROOT] [--staged]

Standard library only, and runnable by whichever interpreter the hook finds on the
``PATH`` (Python 3.10 and later).
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

__all__ = [
    "DEFAULT_DIST_DIR",
    "TSCONFIG",
    "TsconfigError",
    "foreign_dist_dirs",
    "include_entries",
    "main",
    "parse_jsonc",
]

TSCONFIG = "apps/web/tsconfig.json"

#: The dist dir ``next.config.ts`` builds into when ``NEXT_DIST_DIR`` is unset.
DEFAULT_DIST_DIR = ".next"


class TsconfigError(Exception):
    """The tsconfig cannot be read, or does not have a tsconfig's shape."""


def parse_jsonc(text: str) -> object:
    """Parse JSON with the comments and trailing commas a tsconfig may hold.

    Args:
        text: The file's text.

    Returns:
        The parsed value.

    Raises:
        TsconfigError: An unterminated string or comment, or a text that is not JSON
            once its comments and trailing commas are taken out.
    """
    text = text.removeprefix("﻿")
    out: list[str] = []
    pending_comma = False
    index, size = 0, len(text)
    while index < size:
        char, pair = text[index], text[index : index + 2]
        if pair == "//":
            end = text.find("\n", index)
            index = size if end < 0 else end
            continue
        if pair == "/*":
            end = text.find("*/", index + 2)
            if end < 0:
                raise TsconfigError("an unterminated /* comment")
            index = end + 2
            continue
        if char.isspace():
            out.append(char)
            index += 1
            continue
        if pending_comma:
            # A comma followed by nothing but blanks and comments before a closing
            # bracket is a trailing comma, which tsc accepts and JSON does not.
            if char not in "]}":
                out.append(",")
            pending_comma = False
        if char == ",":
            pending_comma = True
            index += 1
            continue
        if char == '"':
            end = index + 1
            while end < size and text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            if end >= size:
                raise TsconfigError("an unterminated string")
            out.append(text[index : end + 1])
            index = end + 1
            continue
        out.append(char)
        index += 1
    if pending_comma:
        out.append(",")
    try:
        return json.loads("".join(out))
    except json.JSONDecodeError as error:
        raise TsconfigError(f"not JSON: {error}") from error


def include_entries(config: object) -> list[str]:
    """The ``include`` list a tsconfig writes, in its order.

    Args:
        config: The parsed tsconfig.

    Returns:
        Its entries; none when it writes no ``include``.

    Raises:
        TsconfigError: The value is not an object, or ``include`` is not a list of
            strings.
    """
    if not isinstance(config, dict):
        raise TsconfigError("a tsconfig is a JSON object")
    written = config.get("include", [])
    if not isinstance(written, list):
        raise TsconfigError("`include` is not a list")
    entries: list[str] = []
    for entry in written:
        if not isinstance(entry, str):
            raise TsconfigError(f"`include` holds an entry that is not a string: {entry!r}")
        entries.append(entry)
    return entries


def foreign_dist_dirs(entries: Iterable[str]) -> list[str]:
    """The entries naming a Next dist dir other than ``.next``, in their order.

    Args:
        entries: The ``include`` entries.

    Returns:
        Each entry whose first path segment starts with ``.next`` and is not ``.next``.
    """
    found: list[str] = []
    for entry in entries:
        head = entry.replace("\\", "/").removeprefix("./").split("/", 1)[0]
        if head.startswith(DEFAULT_DIST_DIR) and head != DEFAULT_DIST_DIR:
            found.append(entry)
    return found


def _staged_text(root: Path) -> str:
    """Read the tsconfig as the git index holds it, which ``GIT_INDEX_FILE`` may redirect.

    Args:
        root: Repository root.

    Returns:
        Its content in the index.

    Raises:
        TsconfigError: If the index does not hold it.
    """
    shown = subprocess.run(
        ["git", "show", f":{TSCONFIG}"], cwd=root, capture_output=True, check=False
    )
    if shown.returncode != 0:
        raise TsconfigError(f"{TSCONFIG} is not in the git index")
    return shown.stdout.decode("utf-8")


def _working_text(root: Path) -> str:
    """Read the tsconfig of the working copy.

    Args:
        root: Repository root.

    Returns:
        Its content on disk.

    Raises:
        TsconfigError: If the file does not exist.
    """
    path = root / TSCONFIG
    if not path.is_file():
        raise TsconfigError(f"{TSCONFIG} does not exist")
    return path.read_text(encoding="utf-8")


def main(argv: list[str]) -> int:
    """Judge the working copy's tsconfig, or the staged one with ``--staged``.

    Args:
        argv: The command line, program name first.

    Returns:
        0 when no other dist dir is named, 1 when one is, 2 when the file cannot be read.
    """
    args = [arg for arg in argv[1:] if not arg.startswith("--")]
    root = Path(args[0]).resolve() if args else Path.cwd()
    staged = "--staged" in argv
    which = f"the staged {TSCONFIG}" if staged else TSCONFIG
    try:
        text = _staged_text(root) if staged else _working_text(root)
        found = foreign_dist_dirs(include_entries(parse_jsonc(text)))
    except TsconfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if not found:
        print(f"{which} names no Next dist dir but {DEFAULT_DIST_DIR}.")
        return 0
    listed = "".join(f"    {entry}\n" for entry in found)
    repair = f", then `git add {TSCONFIG}`." if staged else "."
    print(
        f"error: {which} names a Next dist dir other than {DEFAULT_DIST_DIR} in `include`:\n"
        f"{listed}"
        "`next build` appends these for the NEXT_DIST_DIR it built into (the E2E proof "
        f"server builds into .next-e2e). Delete them{repair}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
