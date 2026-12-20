"""Delete local artefacts — what sessions leave, or an app's build — junction-safe.

Groups:
- `session` (default, `task clean:local`): what sessions leave in the tree — Next proof
  builds, `output/`, `.tmp/`, `.tmp-codex/`, coverage reports, type caches, Playwright
  results. Measured 2026-12-14: 52 of the tree's 80 GB, ignored by git, uploaded by the
  folder's sync. A dry run unless `--apply`.
- `frontend` (`task clean:frontend`): the web app's packages, development build, export
  and coverage.
- `backend` (`task clean:backend`): the API's virtualenv, caches, reports, bytecode.

Each line is a rule:
- a target is deleted only if it sits inside the repository AND git ignores it;
- a junction or symbolic link is removed as a LINK, never followed: two under `.tmp/`
  pointed at the live `apps/web/node_modules` (2026-12-14), and Windows PowerShell 5.1's
  `Remove-Item -Recurse`, which the former clean tasks used, follows them;
- a target in use is skipped unless `--force`: written in the last 30 minutes, or named
  by a running process, on the host or in a container (read from the host, `docker top`);
- every deletion is verified: a target still present is reported PARTIAL, exit code 1;
- `apps/web/.next` keeps its directory, which the dev container mounts its own volume on;
- `exports/` (media) is never a target;
- sizes are APPARENT: a hard-linked file counts once per link.

Run it with the host's Python, 3.12 or later (standard library only, `shutil.rmtree`'s
`onexc`): `clean:backend` deletes the API's
virtualenv itself.

Usage (from the repository root):
    python scripts/dev/clean_local.py                         # session leftovers, dry run
    python scripts/dev/clean_local.py --apply                 # delete them
    python scripts/dev/clean_local.py --group backend --apply # the API's build
    ... --force                                               # in-use targets included
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
#: A target written more recently than this may belong to a session at work.
RECENT_SECONDS = 30 * 60
#: Never walked into when a group matches names below a folder: deleted whole, or not ours.
_NOT_WALKED = {".venv", "node_modules", ".git"}


@dataclass(frozen=True)
class Target:
    """An artefact location, declared with the reason it may go.

    Attributes:
        pattern: A glob relative to the repository root (no `**`) or, with
            `walk_under`, an entry NAME matched below that folder.
        reason: Why it may go, printed beside it.
        keep_directory: Empty the directory but keep it (a mount point).
        walk_under: The folder whose every entry is matched against `pattern`.
    """

    pattern: str
    reason: str
    keep_directory: bool = False
    walk_under: str | None = None


GROUPS: dict[str, tuple[Target, ...]] = {
    "session": (
        Target(
            "apps/web/.next-*", "Next builds of e2e and proof runs (the e2e guide builds .next-e2e)"
        ),
        Target(
            "apps/web/.next",
            "Next's development build, rebuilt by `next dev` (the container mounts its own volume)",
            keep_directory=True,
        ),
        Target("output", "proofs, captures and analyses sessions leave"),
        Target(".tmp", "sessions' scratch copies, caches and worktrees"),
        Target(".tmp-codex", "Codex sessions' scratch"),
        Target("htmlcov", "coverage HTML report, rebuilt by the next coverage run"),
        Target("apps/api/htmlcov", "coverage HTML report, rebuilt by the next coverage run"),
        Target(".mypy_cache", "type-check cache, rebuilt by the next run"),
        Target("apps/api/.mypy_cache", "type-check cache, rebuilt by the next run"),
        Target("apps/web/e2e/test-results", "Playwright results of the last run"),
        Target("apps/web/e2e/playwright-report", "Playwright HTML report"),
        Target(".playwright-mcp", "browser captures of MCP sessions"),
    ),
    "frontend": (
        Target("apps/web/node_modules", "the web app's packages: `pnpm install` brings them back"),
        Target(
            "apps/web/.next",
            "Next's development build (the container mounts its own volume)",
            keep_directory=True,
        ),
        Target("apps/web/out", "static export"),
        Target("apps/web/coverage", "coverage reports"),
    ),
    "backend": (
        Target("apps/api/.venv", "the API's virtualenv: `task setup:backend` brings it back"),
        Target("apps/api/.pytest_cache", "pytest cache"),
        Target("apps/api/.mypy_cache", "type-check cache"),
        Target("apps/api/.ruff_cache", "lint cache"),
        Target("apps/api/htmlcov", "coverage HTML report"),
        Target("apps/api/.coverage", "coverage data"),
        Target("__pycache__", "bytecode cache", walk_under="apps/api"),
        Target("*.pyc", "bytecode", walk_under="apps/api"),
    ),
}


@dataclass(frozen=True)
class Found:
    """A target present in the tree, measured."""

    path: Path
    target: Target
    size: int
    newest: float | None


@dataclass
class Removal:
    """What a deletion did, verified."""

    links: int = 0
    errors: int = 0
    remaining: bool = False


@dataclass
class _Failures:
    """Deletion errors counted by the retry handler."""

    count: int = 0
    seen: list[str] = field(default_factory=list)


def _extended(path: Path | str) -> str:
    """The path in a form Windows accepts past 260 characters."""
    text = str(path)
    if sys.platform == "win32" and not text.startswith("\\\\?\\"):
        return "\\\\?\\" + str(Path(text).resolve()).replace("/", "\\")
    return text


def _is_link(entry: os.DirEntry[str]) -> bool:
    """A symbolic link or, on Windows, any reparse point (a junction)."""
    if entry.is_symlink():
        return True
    if sys.platform == "win32":
        try:
            attributes = entry.stat(follow_symlinks=False).st_file_attributes
        except OSError:
            return False
        return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def _walk(top: Path, skip: frozenset[str] = frozenset()) -> Iterator[os.DirEntry[str]]:
    """Every entry under top, links reported and never entered, `skip` names not entered."""
    stack = [_extended(top)]
    while stack:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            yield entry
            if entry.name in skip or _is_link(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append(entry.path)


def measure(path: Path) -> tuple[int, float | None]:
    """The apparent bytes under path (or of the file) and its newest write, links not followed."""
    if path.is_file() and not path.is_symlink():
        info = path.stat()
        return info.st_size, info.st_mtime
    size, newest = 0, None
    for entry in _walk(path):
        if _is_link(entry) or not entry.is_file(follow_symlinks=False):
            continue
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        size += info.st_size
        newest = info.st_mtime if newest is None else max(newest, info.st_mtime)
    return size, newest


def git_ignored(relatives: Sequence[str], root: Path = REPO_ROOT) -> set[str]:
    """Which of the paths git ignores, in ONE call (a tracked path is never a target)."""
    if not relatives:
        return set()
    answer = subprocess.run(
        ["git", "check-ignore", "--stdin", "-z"],
        cwd=root,
        input="\0".join(relatives).encode("utf-8"),
        capture_output=True,
    )
    return {name for name in answer.stdout.decode("utf-8").split("\0") if name}


def _candidates(target: Target, root: Path) -> list[Path]:
    """The paths a target names under root."""
    if target.walk_under is None:
        return sorted(root.glob(target.pattern))
    base = root / target.walk_under
    if not base.is_dir():
        return []
    return sorted(
        Path(entry.path.removeprefix("\\\\?\\"))
        for entry in _walk(base, skip=frozenset(_NOT_WALKED))
        if not _is_link(entry) and fnmatch.fnmatch(entry.name, target.pattern)
    )


def find(
    group: str = "session",
    root: Path = REPO_ROOT,
    ignored: Callable[[Sequence[str]], set[str]] | None = None,
) -> list[Found]:
    """The group's targets present under root, inside it and ignored by git."""
    resolved_root = root.resolve()
    pairs: list[tuple[Path, Target]] = []
    for target in GROUPS[group]:
        for path in _candidates(target, root):
            if resolved_root not in path.resolve().parents or path.is_symlink():
                continue
            pairs.append((path, target))
    # A target inside another goes with it (a `.pyc` inside a `__pycache__`).
    chosen = {path.resolve() for path, _ in pairs}
    pairs = [(path, target) for path, target in pairs if chosen.isdisjoint(path.resolve().parents)]
    relatives = [path.resolve().relative_to(resolved_root).as_posix() for path, _ in pairs]
    allowed = (ignored or (lambda names: git_ignored(names, root)))(relatives)
    found: list[Found] = []
    for (path, target), relative in zip(pairs, relatives, strict=True):
        if relative in allowed:
            size, newest = measure(path)
            found.append(Found(path, target, size, newest))
    return found


def is_recent(found: Found, now: float) -> bool:
    """Whether the target was written within RECENT_SECONDS, so may be in use."""
    return found.newest is not None and now - found.newest < RECENT_SECONDS


def process_command_lines() -> list[str]:
    """The command lines of the running processes: the host's and every container's."""
    lines: list[str] = []
    if sys.platform == "win32":
        query = [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-CimInstance Win32_Process).CommandLine",
        ]
    else:
        query = ["ps", "-eo", "args"]
    try:
        lines += subprocess.run(
            query, capture_output=True, text=True, timeout=60
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        ids = subprocess.run(
            ["docker", "ps", "-q"], capture_output=True, text=True, timeout=30
        ).stdout.split()
        for container in ids:
            lines += subprocess.run(
                ["docker", "top", container, "-eo", "args"],
                capture_output=True,
                text=True,
                timeout=30,
            ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    return [line for line in lines if line.strip()]


def named_by(relative: str, command_lines: Iterable[str]) -> str | None:
    """A running command line that names the target, or None.

    The full relative path counts anywhere in a line; a dot-folder's own name (`.next-e2e`,
    `.venv`) counts as a path component, since a server started in `apps/web` names
    `.next-e2e/...` alone.
    """
    wanted = relative.lower()
    name = wanted.rsplit("/", 1)[-1]
    component = re.compile(rf"(^|[\s/\"'=]){re.escape(name)}(/|$|[\s\"'])")
    distinctive = name.startswith(".") and len(name) >= 4
    for line in command_lines:
        text = line.replace("\\", "/").lower()
        if wanted in text or (distinctive and component.search(text)):
            return line.strip()[:120]
    return None


def _add_write_bit(path: str) -> None:
    """Give the owner write permission on a path, taking no other permission away.

    Windows reads the write bit as the read-only attribute. On POSIX a mode of
    ``S_IWRITE`` alone would replace every other bit: what a partial deletion leaves
    behind could no longer be read, or a directory listed or crossed, by its owner. A
    link is left alone, since ``chmod`` would follow it out of the tree.
    """
    mode = os.lstat(path).st_mode
    if not stat.S_ISLNK(mode):
        os.chmod(path, stat.S_IMODE(mode) | stat.S_IWRITE)


def _rmtree(path: str, failures: _Failures) -> None:
    """shutil.rmtree, read-only files retried writable, every failure counted."""

    def retry(function: Callable[[str], object], failed: str, _error: object) -> None:
        try:
            _add_write_bit(failed)
            function(failed)
        except OSError:
            failures.count += 1
            failures.seen.append(failed)

    shutil.rmtree(path, onexc=retry)


def _unlink(path: str, failures: _Failures) -> None:
    try:
        os.unlink(path)
    except OSError:
        try:
            _add_write_bit(path)
            os.unlink(path)
        except OSError:
            failures.count += 1
            failures.seen.append(path)


def _unlink_links(top: Path) -> int:
    """Remove every link under top as a link; its target is never entered."""
    removed = 0
    for entry in list(_walk(top)):
        if not _is_link(entry):
            continue
        try:
            if sys.platform == "win32" and entry.is_dir(follow_symlinks=False):
                os.rmdir(entry.path)
            else:
                os.unlink(entry.path)
            removed += 1
        except OSError:
            continue
    return removed


def remove(found: Found) -> Removal:
    """Delete one target, links first, then verify what is left."""
    failures = _Failures()
    path = found.path
    if path.is_file():
        _unlink(_extended(path), failures)
        return Removal(0, failures.count, path.exists())
    links = _unlink_links(path)
    if found.target.keep_directory:
        for entry in list(os.scandir(_extended(path))):
            if entry.is_dir(follow_symlinks=False):
                _rmtree(entry.path, failures)
            else:
                _unlink(entry.path, failures)
        remaining = any(True for _ in os.scandir(_extended(path)))
    else:
        _rmtree(_extended(path), failures)
        remaining = path.exists()
    return Removal(links, failures.count, remaining)


def in_use(found: Found, now: float, command_lines: Iterable[str], root: Path = REPO_ROOT) -> str:
    """Why the target may be in use, or an empty string."""
    if is_recent(found, now):
        return f"written in the last {RECENT_SECONDS // 60} min"
    process = named_by(found.path.resolve().relative_to(root.resolve()).as_posix(), command_lines)
    return f"named by a running process: {process}" if process else ""


def main(argv: list[str]) -> int:
    """List a group's targets; delete them with --apply. Exit 1 when a deletion is partial."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--group", choices=sorted(GROUPS), default="session")
    parser.add_argument("--apply", action="store_true", help="delete (default: a dry run)")
    parser.add_argument("--force", action="store_true", help="include targets that may be in use")
    args = parser.parse_args(argv)

    found = find(args.group)
    commands = process_command_lines() if found and not args.force else []
    now, total, partial = time.time(), 0, 0
    for item in found:
        relative = item.path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
        written = (
            time.strftime("%Y-%m-%d %H:%M", time.localtime(item.newest)) if item.newest else "-"
        )
        line = f"{item.size / 1e9:7.2f} GB  {relative:45}  last write {written}  ({item.target.reason})"
        busy = "" if args.force else in_use(item, now, commands)
        if busy:
            print(f"SKIP  {line}  [{busy}; --force to include]")
            continue
        if not args.apply:
            total += item.size
            print(f"WOULD {line}")
            continue
        result = remove(item)
        if result.remaining or result.errors:
            partial += 1
            print(f"PARTIAL {line}  [{result.errors} error(s), still present: {result.remaining}]")
            continue
        total += item.size
        print(f"DONE  {line}  [{result.links} link(s) unlinked first]")
    verb = "freed" if args.apply else "would free"
    note = "" if args.apply else "  (run with --apply to delete)"
    print(f"{verb}: {total / 1e9:.2f} GB apparent{note}")
    if partial:
        print(f"{partial} target(s) only partly deleted: a file is locked or protected.")
    return 1 if partial else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
