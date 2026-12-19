#!/usr/bin/env python3
"""``AGENTS.md`` is a generated mirror of ``CLAUDE.md`` — never a second copy.

Why
---
Both files exist to tell a coding agent how to work in this repository; they
differ only in which tool reads them. Kept by hand, they drifted the way two
copies always do. Measured 2026-08-27:

* ``AGENTS.md`` held 22 sections against ``CLAUDE.md``'s 40 — a **strict
  subset**, with no content of its own;
* the 18 missing sections included the whole of **"Systemic Rules (hard-won)"**
  and **"Audit-Derived Quality Gates"** — the JSONB-mutation rule, the
  ``AsyncSession`` concurrency rule, timezone-aware UTC, the ``zh-CN`` backend
  canonical, the file-size ratchet, the empty-``except`` ban;
* it also stated a 43 % coverage floor against a real 67 %.

An agent reading the stale file does not merely lack context: it acts, and it
acts against rules the project enforces in CI. So the mirror is generated from
one source and verified, exactly as the release surfaces are. Measured again
2026-12-17: ``apps/web/AGENTS.md`` declared itself generated while no generator
knew it, and had fallen behind ``apps/web/CLAUDE.md`` by six rules.

Contract
--------
Every pair ``agent_rules.PAIRS`` declares is mirrored: its ``AGENTS.md`` = a
generated header + everything in its ``CLAUDE.md`` from the first ``## `` heading
onward, byte for byte. The root ``AGENTS.md`` then carries every area rule
(``agent_rules.AREA_DIR``) under "Area rules", whole: other agents read that file
alone, and Claude Code loads each rule only with the code its paths cover. A
tracked ``CLAUDE.md`` no pair declares is refused rather than left unmirrored.
Edit a ``CLAUDE.md`` or an area rule; run ``task docs:sync-agents``.

``--staged`` judges what the git index holds, for the pre-commit hook: what a
commit carries is not what the working copy says, and a mirror regenerated but not
staged would still leave stale. It never writes: a regeneration there would silently
erase an edit made to an ``AGENTS.md`` by an agent that reads that file.

Usage (from the repo root):
    python scripts/audit/agents_mirror.py [REPO_ROOT] [--fix | --staged]

Standard library only. Imports its sibling ``agent_rules`` by name: run from
``scripts/audit/`` as a script, Python puts that directory first on the path.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

# The directory is injected explicitly because the CI guard loads this file
# out-of-tree (``spec_from_file_location``), where ``sys.path`` does not contain
# ``scripts/audit/``.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:  # pragma: no cover - import plumbing
    sys.path.insert(0, str(_HERE))

import agent_rules  # noqa: E402  (deliberate: needs the sys.path line above)

__all__ = [
    "MirrorError",
    "SOURCE",
    "MIRROR",
    "render_mirror",
    "mirror_is_current",
    "staged_mirror_is_current",
    "write_mirror",
]

SOURCE, MIRROR = agent_rules.PAIRS[0]

#: Header of a generated file. It names the source so a reader who opens the
#: mirror first is told where to edit, and it keeps the "check the available
#: skills" instruction the hand-written file opened with. Its link is relative:
#: every pair's two files share a directory.
_HEADER = """# AGENTS.md

<!-- GENERATED FILE — do not edit.
     Source: CLAUDE.md. Regenerate with `task docs:sync-agents`.
     Verified by `task lint:docs`. -->

This file provides guidance to coding agents working in this repository. It is a
generated mirror of [CLAUDE.md](CLAUDE.md), which is the single source: the two
must never be edited separately.

Always check the available plugins/skills at session start and use the ones
relevant to the current task.
"""

_AREA_RULES = """
## Area rules

Claude Code loads each rule below from `.claude/rules/areas/` when a session reads,
writes or edits a file its paths cover. They are copied here whole for the agents
that read this file alone.
"""


class MirrorError(RuntimeError):
    """A source is missing, has no body to mirror, or cannot be mirrored safely."""


def _body(source_text: str, name: str) -> str:
    """Everything of a source from its first ``## `` heading.

    Raises:
        MirrorError: If the source contains no ``## `` section, which would
            silently produce an empty mirror that "matches".
    """
    # A document may open directly on a section; ``find("\n## ")`` would miss it.
    if source_text.startswith("## "):
        return source_text
    marker = source_text.find("\n## ")
    if marker == -1:
        raise MirrorError(f"{name} has no '## ' section: nothing to mirror")
    return source_text[marker + 1 :]


def _area_section(rules: Sequence[agent_rules.AreaRule]) -> str:
    """The root mirror's last section: every area rule, whole, with what it covers.

    Raises:
        MirrorError: If a rule links relatively: copied to the root, it would break.
    """
    if not rules:
        return ""
    parts = [_AREA_RULES]
    for rule in rules:
        links = agent_rules.relative_links(rule.body)
        if links:
            raise MirrorError(
                f"{rule.rel} links to {links[0]!r} relative to its folder; copied into "
                f"{MIRROR} at the root, the link would break. Name the file in backticks"
            )
        title, body = agent_rules.title_and_body(rule)
        scope = ", ".join(f"`{pattern}`" for pattern in rule.paths) or "every file"
        parts.append(f"\n### {title}\n\nApplies to {scope}. Source: `{rule.rel}`.\n\n{body}\n")
    return "".join(parts)


def _render(
    source_text: str, rules: Sequence[agent_rules.AreaRule] = (), name: str = SOURCE
) -> str:
    """Build a mirror from its source, and, for the root, from the area rules.

    Copying the body VERBATIM is only correct because each mirror sits beside its
    source: every relative link and code path resolves from the same base. Moving
    either file would silently break every link in the mirror, which is why the
    pairs are declared together and a guard asserts the root pair stays at the root.

    Args:
        source_text: The content of the ``CLAUDE.md``.
        rules: The area rules, for the root mirror only.
        name: The source's path, for the error message.

    Returns:
        The exact expected content of the ``AGENTS.md``.

    Raises:
        MirrorError: If the source has no section, or an area rule links relatively.
    """
    return _HEADER + "\n" + _body(source_text, name) + _area_section(rules)


def render_mirror(root: Path) -> str:
    """Build the exact expected content of the root ``AGENTS.md`` from the working copy.

    Raises:
        MirrorError: If the source is absent, has no ``## `` section, or a rule links
            relatively.
    """
    source = root / SOURCE
    if not source.is_file():
        raise MirrorError(f"source of truth missing: {SOURCE}")
    return _render(source.read_text(encoding="utf-8"), agent_rules.read_area_rules(root))


def _indexed(root: Path) -> list[str] | None:
    """Every path the git index holds (``GIT_INDEX_FILE`` honoured), or None outside git."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=False)
    if listed.returncode != 0:
        return None
    return [path for path in listed.stdout.decode("utf-8").split("\0") if path]


def _refuse_undeclared(indexed: list[str] | None) -> None:
    """A ``CLAUDE.md`` no pair declares would reach Claude and never another agent."""
    if indexed is None:
        return
    declared = {source for source, _ in agent_rules.PAIRS}
    stray = sorted(
        path for path in indexed if path.rsplit("/", 1)[-1] == "CLAUDE.md" and path not in declared
    )
    if stray:
        raise MirrorError(
            f"{stray[0]} is a CLAUDE.md no pair declares: declare it with its AGENTS.md "
            "in scripts/audit/agent_rules.py, or move its lines to an area rule"
        )


def _expected(root: Path) -> dict[str, str]:
    """Every mirror the working copy implies, by path."""
    _refuse_undeclared(_indexed(root))
    expected = {MIRROR: render_mirror(root)}
    for source, mirror in agent_rules.PAIRS[1:]:
        path = root / source
        if path.is_file():
            expected[mirror] = _render(path.read_text(encoding="utf-8"), name=source)
    return expected


def mirror_is_current(root: Path) -> bool:
    """True when every ``AGENTS.md`` on disk equals its render."""
    for mirror, text in _expected(root).items():
        path = root / mirror
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            return False
    return True


def _staged_text(root: Path, name: str) -> str:
    """Read a file as the git index holds it, which ``GIT_INDEX_FILE`` may redirect.

    Args:
        root: Repository root.
        name: The file, relative to the root.

    Returns:
        Its content in the index.

    Raises:
        MirrorError: If the index does not hold it.
    """
    shown = subprocess.run(["git", "show", f":{name}"], cwd=root, capture_output=True, check=False)
    if shown.returncode != 0:
        raise MirrorError(f"{name} is not in the git index")
    return shown.stdout.decode("utf-8")


def staged_mirror_is_current(root: Path) -> bool:
    """True when the index holds every ``AGENTS.md`` as the render of its own sources.

    Args:
        root: Repository root.

    Returns:
        Whether the files a commit would carry agree.

    Raises:
        MirrorError: If the index lacks a file of a pair, a source has no section, a
            ``CLAUDE.md`` is undeclared, or an area rule links relatively.
    """
    indexed = _indexed(root)
    if indexed is None:
        raise MirrorError("not a git checkout: there is no index to judge")
    _refuse_undeclared(indexed)
    rules = [
        agent_rules.parse_area_rule(path, _staged_text(root, path))
        for path in sorted(indexed)
        if agent_rules.is_area_rule(path)
    ]
    if _staged_text(root, MIRROR) != _render(_staged_text(root, SOURCE), rules):
        return False
    held = set(indexed)
    for source, mirror in agent_rules.PAIRS[1:]:
        if source in held and _staged_text(root, mirror) != _render(
            _staged_text(root, source), name=source
        ):
            return False
    return True


def write_mirror(root: Path) -> None:
    """Regenerate every ``AGENTS.md`` from its sources.

    Written with an explicit ``\\n`` newline so the file is byte-identical on
    Windows and Linux; a CRLF mirror would fail its own comparison in CI.
    """
    for mirror, text in _expected(root).items():
        (root / mirror).write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    """Check (or regenerate) the mirrors."""
    args = [arg for arg in argv[1:] if not arg.startswith("--")]
    root = Path(args[0]).resolve() if args else Path.cwd()

    try:
        if "--fix" in argv:
            write_mirror(root)
            print(f"{MIRROR} files regenerated from their {SOURCE} and the area rules.")
            return 0
        if "--staged" in argv:
            if staged_mirror_is_current(root):
                print(f"The staged {MIRROR} files are in sync with what they mirror.")
                return 0
            print(
                f"error: a staged {MIRROR} is not the render of what the index holds. "
                f"A rule changed in a {SOURCE} or an area rule: run `task docs:sync-agents`, "
                f"then `git add` the {MIRROR} files. An {MIRROR} edited by hand: move the "
                f"change into its source first, or the regeneration erases it.",
                file=sys.stderr,
            )
            return 1
        if mirror_is_current(root):
            print(f"Every {MIRROR} is in sync with what it mirrors.")
            return 0
    except (MirrorError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(
        f"error: an {MIRROR} has drifted from what it mirrors. It is GENERATED — edit its "
        f"{SOURCE} or the area rule, then run `task docs:sync-agents`.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
