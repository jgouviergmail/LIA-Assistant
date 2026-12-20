"""The clean tasks delete only declared, ignored artefacts, never follow a link, say a failure.

On 2026-12-14 two junctions under `.tmp/` pointed at the live `apps/web/node_modules`: a
deletion that followed them would have emptied the working tree's dependencies, and the
former `clean:frontend`/`clean:backend` deleted with Windows PowerShell 5.1's
`Remove-Item -Recurse`, which follows them. These tests pin the rules of
`scripts/dev/clean_local.py` (`task clean:local`, `clean:frontend`, `clean:backend`) on
throwaway trees.
"""

from __future__ import annotations

import importlib.util
import os
import stat
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

TOOL_PATH = repo_root_or_skip() / "scripts" / "dev" / "clean_local.py"


def _load_tool() -> ModuleType:
    if not TOOL_PATH.exists():
        pytest.skip("needs the full repository checkout (scripts/dev).")
    spec = importlib.util.spec_from_file_location("clean_local", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _file(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _everything(names: Sequence[str]) -> set[str]:
    return set(names)


def _link_directory(link: Path, target: Path) -> None:
    """A junction on Windows, a symbolic link elsewhere; skips when neither can be made."""
    if sys.platform == "win32":
        try:
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
            return
        except ImportError, OSError:
            pass
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        pytest.skip("this host can make neither a junction nor a directory link")


def _relative(found: list[object], root: Path) -> list[str]:
    return sorted(Path(item.path).resolve().relative_to(root.resolve()).as_posix() for item in found)  # type: ignore[attr-defined]


def test_only_declared_targets_git_ignores_are_found(tmp_path: Path) -> None:
    tool = _load_tool()
    _file(tmp_path / "output" / "capture.png")
    _file(tmp_path / "htmlcov" / "index.html")
    _file(tmp_path / "apps" / "web" / ".next-e2e-topic" / "page.js")
    _file(tmp_path / "exports" / "film.mp4")  # media: declared nowhere
    found = tool.find("session", tmp_path, ignored=lambda names: set(names) - {"htmlcov"})
    assert _relative(found, tmp_path) == ["apps/web/.next-e2e-topic", "output"]


def test_a_link_inside_a_target_is_removed_without_touching_what_it_points_at(
    tmp_path: Path,
) -> None:
    tool = _load_tool()
    live = _file(tmp_path / "live" / "node_modules" / "keep.txt", "live dependency")
    _file(tmp_path / "output" / "capture.png")
    _link_directory(tmp_path / "output" / "node_modules", live.parent)
    (found,) = tool.find("session", tmp_path, ignored=_everything)

    removal = tool.remove(found)

    assert (removal.links, removal.errors, removal.remaining) == (1, 0, False)
    assert not (tmp_path / "output").exists()
    assert live.read_text(encoding="utf-8") == "live dependency"


def test_the_development_build_keeps_its_directory_for_the_containers_volume(
    tmp_path: Path,
) -> None:
    tool = _load_tool()
    _file(tmp_path / "apps" / "web" / ".next" / "cache" / "chunk.js")
    (found,) = tool.find("frontend", tmp_path, ignored=_everything)

    removal = tool.remove(found)

    assert not removal.remaining
    assert (tmp_path / "apps" / "web" / ".next").is_dir()
    assert list((tmp_path / "apps" / "web" / ".next").iterdir()) == []


def test_a_target_written_recently_or_named_by_a_process_may_be_in_use(tmp_path: Path) -> None:
    tool = _load_tool()
    _file(tmp_path / "apps" / "web" / ".next-e2e" / "server.js")
    (found,) = tool.find("session", tmp_path, ignored=_everything)
    later = time.time() + tool.RECENT_SECONDS + 1

    assert tool.in_use(found, time.time(), [], tmp_path).startswith("written in the last")
    assert tool.in_use(found, later, ["node /usr/bin/unrelated.js"], tmp_path) == ""
    # A server started in apps/web names its build by the folder's own name.
    serving = "node .next-e2e/standalone/apps/web/server.js"
    assert "named by a running process" in tool.in_use(found, later, [serving], tmp_path)


def test_the_backend_group_finds_bytecode_below_the_api_but_never_inside_its_venv(
    tmp_path: Path,
) -> None:
    tool = _load_tool()
    api = tmp_path / "apps" / "api"
    _file(api / "src" / "domain" / "__pycache__" / "module.cpython-314.pyc")
    _file(api / "scripts" / "stray.pyc")
    _file(api / ".venv" / "Lib" / "site-packages" / "pkg" / "__pycache__" / "x.pyc")
    _file(api / ".coverage")

    found = tool.find("backend", tmp_path, ignored=_everything)

    assert _relative(found, tmp_path) == [
        "apps/api/.coverage",
        "apps/api/.venv",
        "apps/api/scripts/stray.pyc",
        "apps/api/src/domain/__pycache__",
    ]


def test_a_deletion_that_leaves_something_behind_is_reported_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = _load_tool()
    locked = _file(tmp_path / "output" / "locked.bin")
    _file(tmp_path / "output" / "free.bin")
    (found,) = tool.find("session", tmp_path, ignored=_everything)
    real_unlink = os.unlink

    def refuse_the_locked_file(path: str | os.PathLike[str], *, dir_fd: int | None = None) -> None:
        # Linux's rmtree unlinks by name relative to dir_fd: forwarded as it came.
        if str(path).endswith("locked.bin"):
            raise PermissionError("in use")
        real_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", refuse_the_locked_file)
    removal = tool.remove(found)

    assert removal.errors >= 1
    assert removal.remaining
    assert locked.exists()


def test_a_retry_adds_the_write_bit_and_takes_no_other_permission_away(tmp_path: Path) -> None:
    # A mode of S_IWRITE alone left, on Linux, a survivor nobody could read and a folder
    # nobody could cross (the CI runner, not root, found `locked.bin` gone). Windows reads
    # the bit as the read-only attribute, which this clears all the same.
    tool = _load_tool()
    folder = tmp_path / "kept"
    folder.mkdir()
    read_only = _file(folder / "read-only.txt")
    read_only.chmod(stat.S_IREAD)
    for path in (folder, read_only):
        before = stat.S_IMODE(os.stat(path).st_mode)
        tool._add_write_bit(str(path))
        after = stat.S_IMODE(os.stat(path).st_mode)
        assert after & before == before, (path.name, oct(before), oct(after))
        assert after & stat.S_IWRITE, (path.name, oct(after))
