"""Every environment variable the code reads is documented in `.env.example`.

The check lived inline in the pre-commit hook alone, so it saw only the files a
commit staged and ran nowhere else: new code reached it for the first time in
the release commit, after the long gates (v3.6.0, v6.0.0 and v7.0.0 commits were
refused by it, 2026-10-24 to 2026-12-13). Here it is ONE implementation, run on
every tracked Python file by `task lint:hygiene` (CI and `ci:fast`) and by the
hook (ADR-151: the workflow orchestrates, a gate nobody can run before
committing is no gate).

A read is found in the AST, never by its spelling: `os.getenv(X)`, an imported
`getenv(X)`, `os.environ.get(X)`, `environ.get(X)`, or `os.environ[X]` /
`environ[X]` in load context — a write (`environ[X] = ...`, `setdefault`) is no
read. X is a literal or a constant the repository declares (`NAME_ENV = "NAME"`,
read bare or as `module.NAME_ENV`). Code whose environment is not the instance's is left out
by LOCATION, never by name, each place with its reason: a runtime read of the
same name elsewhere is still caught, because the runtime file stays in the scan.

Usage (from the repository root):
    python scripts/audit/env_example_refs.py            # every tracked .py file
    python scripts/audit/env_example_refs.py FILE...    # these files only
"""

from __future__ import annotations

import ast
import functools
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Where the environment read is not the instance's, and why (one entry, one reason).
EXCLUDED_LOCATIONS: tuple[tuple[str, str], ...] = (
    (
        r"(^|/)alembic/versions/",
        "a migration runs once, during an upgrade, against a LEGACY environment "
        "(ADR-278 reads a retired OLLAMA_NUM_CTX only to carry its value over)",
    ),
    (
        r"(^|/)tests/",
        "a test harness reads test configuration, selected explicitly for disposable "
        "infrastructure (never TEST_* by name: a runtime read must stay documented)",
    ),
    (
        r"^apps/api/scripts/[a-z_]+/probe[a-z_]*\.py$",
        "a probe measures a provider on a key the operator hands it for one run",
    ),
    (
        r"^scripts/audit/",
        "a repository instrument reads its runner's environment (GITHUB_ACTIONS, the CI's "
        "diff-coverage base), never an instance's",
    ),
    (
        r"^docs/superpowers/qualification/",
        "a qualification harness keeps the scripts a dated measurement ran, as evidence",
    ),
    (
        r"^scripts/optim/",
        "a repository instrument analysing the env templates (its `VAR_NAME` is a pattern "
        "described in a comment)",
    ),
    (
        r"^scripts/grafana/",
        "an operator tool publishing the dashboards, from the workstation, to the Grafana "
        "it is pointed at",
    ),
    (
        r"^apps/api/scripts/benchmark/",
        "a benchmark harness signs in with a measurement account the operator hands it",
    ),
    (
        r"^apps/api/scripts/train_pattern_learner\.py$",
        "a developer tool authenticating with the developer's own session cookie",
    ),
    (
        r"^apps/api/src/infrastructure/browser/server\.py$",
        "the browser service is given none of the instance's environment by design "
        "(ADR-059 (h)): compose writes its variables as literals, and .env.example forbids "
        "BROWSER_CHROMIUM_EXECUTABLE; the operator's choice (BROWSER_CHROMIUM_SANDBOX) is "
        "compose's substitution and stays declared there",
    ),
    (
        r"^infrastructure/claude-cli/host/",
        "the host kit runs on the host under the operator's account (ADR-408) and reads only "
        "what its own runner wrote for one run",
    ),
    (
        r"^devices/companion/",
        "the companion's firmware tools run on the maintainer's workstation inside ESP-IDF "
        "and read its build environment (IDF_TARGET, SDKCONFIG_DEFAULTS), never the "
        "instance's; the device's own settings live in config/user_config.h (ADR-424)",
    ),
)

#: Names that are never configuration, and why.
EXCLUDED_NAMES: tuple[tuple[str, str], ...] = (
    (r"^LIA_KEY_", "a per-run sandbox token the API writes into a child container (ADR-298)"),
    (r"_GOLDEN_WRITE$", "a golden file's regeneration switch, read by one test"),
    (r"^(GITHUB_TOKEN|GH_TOKEN)$", "the CI's or the developer's own GitHub credential"),
)

_QUOTED = re.compile(r'(?:os\.environ\[|os\.getenv\(|environ\.get\()"([A-Z][A-Z_0-9]+)"')
_CONSTANT = re.compile(r"(?:os\.environ\[|os\.getenv\(|environ\.get\()([A-Z][A-Z_0-9]+)\b")
_DOCUMENTED = re.compile(r"^([A-Z_]+)=", re.MULTILINE)
#: What an environment variable's name looks like (a read of anything else is a computed key).
_VARIABLE = re.compile(r"[A-Z][A-Z_0-9]+")
#: Where a constant naming a variable is declared.
_CONSTANT_HOMES = ("apps/api/src", "scripts")


def excluded_location(path: str) -> str | None:
    """The reason a file's environment reads are not the instance's, or None.

    Args:
        path: Repository-relative POSIX path.

    Returns:
        The written reason, or None when the file is scanned.
    """
    for pattern, reason in EXCLUDED_LOCATIONS:
        if re.search(pattern, path):
            return reason
    return None


def excluded_name(name: str) -> bool:
    """Whether a variable name is never instance configuration."""
    return any(re.search(pattern, name) for pattern, _ in EXCLUDED_NAMES)


def documented_names(env_example: str) -> set[str]:
    """The keys `.env.example` declares (``KEY=value`` lines, comments ignored)."""
    return set(_DOCUMENTED.findall(env_example))


_DECLARATION = re.compile(
    r'^([A-Z][A-Z_0-9]+)(?:: *[A-Za-z]+)? *= *"([A-Z][A-Z_0-9]+)"', re.MULTILINE
)
_NOT_SOURCES = {"__pycache__", ".venv", "node_modules", ".git"}


@functools.lru_cache(maxsize=4)
def _declared_constants(root: Path) -> dict[str, str]:
    """Every `NAME = "VALUE"` the constant homes declare, read in ONE pass (first wins)."""
    declared: dict[str, str] = {}
    for home in _CONSTANT_HOMES:
        for path in sorted((root / home).rglob("*.py")):
            if _NOT_SOURCES.intersection(path.parts):
                continue
            for name, value in _DECLARATION.findall(
                path.read_text(encoding="utf-8", errors="replace")
            ):
                declared.setdefault(name, value)
    return declared


def referenced_names(paths: Iterable[str], root: Path = REPO_ROOT) -> dict[str, list[str]]:
    """Every variable the scanned files read, with the files reading it.

    Args:
        paths: Repository-relative POSIX paths of Python files.
        root: The repository root.

    Returns:
        Variable name -> files reading it. An unresolvable constant is kept under
        its own identifier rather than lost.
    """
    found: dict[str, list[str]] = {}
    for path in paths:
        if excluded_location(path) is not None:
            continue
        file = root / path
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        if "environ" not in text and "getenv" not in text:
            continue
        for name in _read_names(text, _declared_constants(root)):
            if not excluded_name(name):
                found.setdefault(name, []).append(path)
    return found


def _is_environ(node: ast.expr) -> bool:
    """`os.environ` or an imported `environ`."""
    return (isinstance(node, ast.Attribute) and node.attr == "environ") or (
        isinstance(node, ast.Name) and node.id == "environ"
    )


def _named(node: ast.expr, declared: dict[str, str]) -> str | None:
    """The variable a read names: a literal, or a constant (`NAME`, `module.NAME`) resolved."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    identifier = (
        node.id
        if isinstance(node, ast.Name)
        else node.attr if isinstance(node, ast.Attribute) else None
    )
    if identifier is None or not identifier.isupper():
        return None  # computed at run time: no name to hold the template to
    return declared.get(identifier, identifier)


def _read_names(text: str, declared: dict[str, str]) -> set[str]:
    """The variables a source READS — never what it writes (`environ[...] = `, `setdefault`).

    Reads by the AST: `os.getenv(X)`, `getenv(X)`, `os.environ.get(X)`, `environ.get(X)`,
    `os.environ[X]` and `environ[X]` in load context. A source the AST cannot parse falls
    back to the textual reading, so nothing leaves the scan unread.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        textual = set(_QUOTED.findall(text))
        textual.update(declared.get(constant, constant) for constant in _CONSTANT.findall(text))
        return textual
    names: set[str] = set()
    for node in ast.walk(tree):
        argument: ast.expr | None = None
        if isinstance(node, ast.Call) and node.args:
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "getenv") or (
                isinstance(func, ast.Name) and func.id == "getenv"
            ):
                argument = node.args[0]
            elif isinstance(func, ast.Attribute) and func.attr == "get" and _is_environ(func.value):
                argument = node.args[0]
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Load)
            and _is_environ(node.value)
        ):
            argument = node.slice
        if argument is not None:
            name = _named(argument, declared)
            if name is not None and _VARIABLE.fullmatch(name):
                names.add(name)
    return names


def missing_names(paths: Iterable[str], root: Path = REPO_ROOT) -> dict[str, list[str]]:
    """The variables read by the scanned files and absent from `.env.example`."""
    documented = documented_names((root / ".env.example").read_text(encoding="utf-8"))
    return {
        name: sorted(files)
        for name, files in sorted(referenced_names(paths, root).items())
        if name not in documented
    }


def tracked_python_files(root: Path = REPO_ROOT) -> list[str]:
    """Every Python file git holds (the index: a staged new file counts)."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return sorted(name for name in listed.split("\0") if name)


def main(argv: list[str]) -> int:
    """Report the undocumented variables; exit 1 when there is one."""
    paths = argv or tracked_python_files()
    missing = missing_names(paths)
    if not missing:
        print(f"OK   .env.example documents every variable read ({len(paths)} files scanned)")
        return 0
    print("Environment variables read by the code but missing from .env.example:")
    for name, files in missing.items():
        print(f"    - {name}  ({', '.join(files[:3])}{' …' if len(files) > 3 else ''})")
    print("  Add each to .env.example with its default, or, when the code's environment is not")
    print("  the instance's, declare its LOCATION with a reason in EXCLUDED_LOCATIONS.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
