"""Tracked-imports guard (Python): a module git holds never imports a file git does not hold.

Measured 2026-12-05, while preparing v6.2.0. Twenty-one tracked tests imported
``tests.helpers.debug_observation`` and one imported ``tests.helpers.debug_execution``.
The root ``.gitignore`` carries ``debug_*.py`` for scratch scripts, with an exception
for ``apps/api/src`` alone (v1.27.12 had already lost ``debug_metrics_stages.py`` to
the same rule). Every local gate passed, because both files were on disk; a fresh
clone, and therefore CI, would have failed each of those tests with an
``ImportError``. Nothing read it: an ignored file never shows in ``git status``.

The INDEX says what a clone receives. This guard lists what lies on disk under
``apps/api`` without being in the index (untracked or ignored; caches and the
virtual environment aside), maps each Python file to the module name it is imported
by, and refuses a tracked module that imports one. Imports are read from the syntax
tree (``import x``, ``from x import y``, ``from pkg import module``, relative imports),
never from a quoted string. A name computed at run time and handed to
``importlib.import_module`` is out of its reach; the test
``test_a_computed_import_name_is_out_of_reach`` states that cut.

The frontend twin is ``apps/web/src/__tests__/tracked-imports.guard.test.ts``.
"""

from __future__ import annotations

import ast
import subprocess
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()

#: The package root of the backend: ``src``, ``tests``, ``scripts`` and ``alembic``
#: are imported relative to it (pytest's rootdir, the image's working directory).
API_PREFIX = PurePosixPath("apps/api")

#: Ignored directories that never hold first-party source, so they are not walked.
_NEVER_SOURCE = frozenset(
    {
        ".venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "htmlcov",
        "node_modules",
    }
)


def _git_paths(*arguments: str) -> list[str]:
    """Paths a ``git ls-files -z`` call lists, relative to the repository root."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", *arguments],
        capture_output=True,
        check=True,
        cwd=REPO_ROOT,
    ).stdout
    return [raw.decode("utf-8") for raw in listing.split(b"\0") if raw]


def module_name(relative: str) -> str | None:
    """The dotted module a backend file is imported as, or None outside ``apps/api``.

    Args:
        relative: A path relative to the repository root, with forward slashes.

    Returns:
        ``tests.helpers.debug_observation`` for
        ``apps/api/tests/helpers/debug_observation.py``, the package name for an
        ``__init__.py``, None for a file that is not a Python module of the backend.
    """
    path = PurePosixPath(relative)
    if path.suffix != ".py" or not path.is_relative_to(API_PREFIX):
        return None
    parts = list(path.relative_to(API_PREFIX).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts else None


def _package_of(importer: str) -> list[str]:
    """The package components a relative import of ``importer`` starts from."""
    path = PurePosixPath(importer).relative_to(API_PREFIX)
    return list(path.parent.parts)


def imported_modules(source: str, importer: str) -> set[str]:
    """Every dotted name a module's imports may resolve to a file.

    ``import a.b.c`` loads ``a``, ``a.b`` and ``a.b.c``; ``from a.b import c`` loads
    ``a``, ``a.b`` and, when ``c`` is a submodule, ``a.b.c``. A relative import is
    resolved against the importer's package. The over-approximation is deliberate:
    a candidate only matters when a file of that exact name is on disk untracked.

    Args:
        source: The importer's text.
        importer: The importer's path relative to the repository root.

    Returns:
        The candidate module names.
    """
    names: set[str] = set()

    def _with_parents(dotted: str) -> Iterator[str]:
        parts = dotted.split(".")
        for end in range(1, len(parts) + 1):
            yield ".".join(parts[:end])

    for node in ast.walk(ast.parse(source, filename=importer)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.update(_with_parents(alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = _package_of(importer)
                if node.level > 1:
                    base = base[: len(base) - (node.level - 1)]
                parent = ".".join([*base, *([node.module] if node.module else [])])
            else:
                parent = node.module or ""
            if parent:
                names.update(_with_parents(parent))
            for alias in node.names:
                if alias.name != "*":
                    names.add(f"{parent}.{alias.name}" if parent else alias.name)
    return names


def _untracked_backend_modules() -> dict[str, str]:
    """Module name → path of every backend Python file on disk but not in the index."""
    untracked = _git_paths("--others", "--exclude-standard", "--", str(API_PREFIX))
    ignored = _git_paths(
        "--others", "--ignored", "--exclude-standard", "--directory", "--", str(API_PREFIX)
    )
    candidates: list[str] = [*untracked]
    for entry in ignored:
        if not entry.endswith("/"):
            candidates.append(entry)
            continue
        directory = REPO_ROOT / entry
        if directory.name in _NEVER_SOURCE or not directory.is_dir():
            continue
        candidates.extend(
            file.relative_to(REPO_ROOT).as_posix()
            for file in directory.rglob("*.py")
            if not _NEVER_SOURCE.intersection(file.relative_to(directory).parts)
        )
    modules: dict[str, str] = {}
    for candidate in candidates:
        name = module_name(candidate)
        if name is not None:
            modules[name] = candidate
    return modules


def unresolved_imports(
    tracked: Iterable[str], untracked: dict[str, str], root: Path = REPO_ROOT
) -> list[str]:
    """``importer -> module`` for each tracked module importing an untracked file.

    Args:
        tracked: Paths in the index, relative to ``root``.
        untracked: Module name → path of the backend files git does not hold.
        root: The checkout the paths are read from.

    Returns:
        One line per offending import, sorted.
    """
    if not untracked:
        return []
    leaves = {name.rsplit(".", 1)[-1] for name in untracked}
    missing: set[str] = set()
    for importer in tracked:
        if module_name(importer) is None:
            continue
        path = root / importer
        if not path.is_file():  # tracked, deleted in the working tree
            continue
        source = path.read_text(encoding="utf-8")
        if not any(leaf in source for leaf in leaves):
            continue
        for name in imported_modules(source, importer) & untracked.keys():
            missing.add(f"{importer} -> {name} ({untracked[name]})")
    return sorted(missing)


def _candidate_importers(untracked: dict[str, str]) -> list[str]:
    """Tracked backend files whose text names an untracked module's last component.

    ``git grep`` reads the tracked files in C, so the syntax tree is built only for
    the few files that could import one (reading every module from Python costs a
    minute on a Windows checkout under an antivirus).
    """
    if not untracked:
        return []
    patterns = [arg for name in untracked for arg in ("-e", name.rsplit(".", 1)[-1])]
    found = subprocess.run(
        ["git", "grep", "-l", "-z", "-F", *patterns, "--", f"{API_PREFIX}/*.py"],
        capture_output=True,
        check=False,  # exit 1 = no match
        cwd=REPO_ROOT,
    )
    if found.returncode not in (0, 1):
        raise RuntimeError(found.stderr.decode("utf-8", "replace"))
    return [raw.decode("utf-8") for raw in found.stdout.split(b"\0") if raw]


def test_no_tracked_module_imports_a_file_git_does_not_hold() -> None:
    untracked = _untracked_backend_modules()
    missing = unresolved_imports(_candidate_importers(untracked), untracked)
    assert missing == [], (
        "These tracked modules import files git does not hold, so a fresh clone (and CI) "
        "fails them with an ImportError. Stage the files, or anchor the ignore rule that "
        "hides them (`git check-ignore -v <path>` names it):\n" + "\n".join(missing)
    )


def test_the_guard_reads_the_backend_index() -> None:
    tracked = [path for path in _git_paths("--", str(API_PREFIX)) if module_name(path)]
    assert len(tracked) > 1_000, "the guard must read the backend's tracked modules"
    held = {"tests.helpers.observation_process": "apps/api/tests/helpers/observation_process.py"}
    importers = _candidate_importers(held)
    assert importers, "git grep must find the importers of a module the tests use"
    assert set(importers) <= set(tracked)


def test_the_helpers_that_motivated_it_are_held() -> None:
    importer = "apps/api/tests/unit/core/test_turn_verdicts.py"
    source = (REPO_ROOT / importer).read_text(encoding="utf-8")
    assert "tests.helpers.debug_observation" in imported_modules(source, importer)
    assert "apps/api/tests/helpers/debug_observation.py" in _git_paths(
        "--", "apps/api/tests/helpers/debug_observation.py"
    )


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("apps/api/tests/helpers/debug_observation.py", "tests.helpers.debug_observation"),
        ("apps/api/src/core/__init__.py", "src.core"),
        ("apps/api/scripts/llm/ollama_speech_probe.py", "scripts.llm.ollama_speech_probe"),
        ("apps/web/src/lib/x.ts", None),
        ("scripts/audit/doc_audit.py", None),
    ],
)
def test_a_file_maps_to_the_module_it_is_imported_as(relative: str, expected: str | None) -> None:
    assert module_name(relative) == expected


def test_every_import_form_names_its_module() -> None:
    importer = "apps/api/tests/unit/domains/x/test_y.py"
    source = "\n".join(
        [
            "import tests.helpers.alpha",
            "from tests.helpers.beta import gamma",
            "from tests.helpers import delta",
            "from . import epsilon",
            "from ..sibling import zeta",
            "from .local import *",
        ]
    )
    names = imported_modules(source, importer)
    assert {
        "tests.helpers.alpha",
        "tests.helpers.beta",
        "tests.helpers.delta",
        "tests.unit.domains.x.epsilon",
        "tests.unit.domains.sibling",
        "tests.unit.domains.sibling.zeta",
        "tests.unit.domains.x.local",
    } <= names


def test_an_untracked_import_is_refused(tmp_path: Path) -> None:
    importer = "apps/api/tests/unit/test_fixture_guarded.py"
    target = tmp_path / importer
    target.parent.mkdir(parents=True)
    target.write_text("from tests.helpers.scratch_helper import probe\n", encoding="utf-8")
    untracked = {"tests.helpers.scratch_helper": "apps/api/tests/helpers/scratch_helper.py"}
    assert unresolved_imports([importer], untracked, root=tmp_path) == [
        f"{importer} -> tests.helpers.scratch_helper (apps/api/tests/helpers/scratch_helper.py)"
    ]
    assert unresolved_imports([importer], {}, root=tmp_path) == []


def test_a_computed_import_name_is_out_of_reach() -> None:
    source = "import importlib\nimportlib.import_module('tests.helpers.' + 'scratch')\n"
    names = imported_modules(source, "apps/api/tests/unit/test_z.py")
    assert "tests.helpers.scratch" not in names
