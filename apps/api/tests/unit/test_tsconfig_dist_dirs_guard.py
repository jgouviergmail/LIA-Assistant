"""Guard: ``apps/web/tsconfig.json`` names no Next.js dist dir but ``.next``.

Why
---
``next build`` writes the type globs of the dist dir it builds into back into the
tsconfig's ``include`` (``<distDir>/types/**/*.ts`` and ``<distDir>/dev/types/**/*.ts``,
read on Next 16.4.5). The hermetic E2E proof server builds into ``.next-e2e``, so every
local proof leaves two lines in a tracked file that outlive the directory they name: the
v6.1.0 release took them out by hand before staging on 2026-12-03, and the list once
carried dead ``.next-e2e-md`` and ``.next-e2e-cap`` entries.

The rule lives in ``scripts/audit/tsconfig_dist_dirs.py``, shared by this suite (the
file on disk, in CI) and the pre-commit hook (the file the commit carries). Both halves
are proven here: the rule on the lines a build really appends, and the hook end to end
in a throwaway repository.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._git_sandbox import (
    isolate_from_the_running_repository,
    isolated_git_env,
    run_git,
)
from tests._repo_paths import repo_root_or_skip

REPO_ROOT = repo_root_or_skip()
CHECK_PATH = REPO_ROOT / "scripts" / "audit" / "tsconfig_dist_dirs.py"
HOOK_PATH = REPO_ROOT / ".github" / "hooks" / "pre-commit"

pytestmark = pytest.mark.unit

_MODULE_NAME = "_lia_audit_tsconfig_dist_dirs"


def _load() -> ModuleType:
    """Load the check shared with the pre-commit hook."""
    cached = sys.modules.get(_MODULE_NAME)
    if cached is not None:
        return cached
    if not CHECK_PATH.is_file():
        pytest.skip(
            "guard needs the full repository checkout (scripts/audit/tsconfig_dist_dirs.py)."
        )
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, CHECK_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:  # pragma: no cover - a failed import must not leave a stub
        del sys.modules[_MODULE_NAME]
        raise
    return module


_check = _load()

#: What ``getTypeDefinitionGlobPatterns(".next-e2e")`` returns in a build (Next 16.4.5,
#: shortest first): the two lines the E2E proof server's ``next build`` appends.
_E2E_BUILD_LINES = (".next-e2e/types/**/*.ts", ".next-e2e/dev/types/**/*.ts")

_CLEAN = (
    "{\n"
    '  "compilerOptions": { "strict": true },\n'
    "  // Enumerated on purpose.\n"
    '  "include": [\n'
    '    "next-env.d.ts",\n'
    '    "src/**/*.ts",\n'
    '    ".next/types/**/*.ts",\n'
    '    ".next/dev/types/**/*.ts"\n'
    "  ],\n"
    '  "exclude": ["node_modules"]\n'
    "}\n"
)


def _after_an_e2e_build(text: str) -> str:
    """The tsconfig as ``next build`` leaves it for ``NEXT_DIST_DIR=.next-e2e``."""
    last = '    ".next/dev/types/**/*.ts"\n'
    assert text.count(last) == 1
    appended = "".join(f',\n    "{line}"' for line in _E2E_BUILD_LINES)
    return text.replace(last, last.rstrip("\n") + appended + "\n")


def _entries(text: str) -> list[str]:
    return list(_check.include_entries(_check.parse_jsonc(text)))


class TestRepository:
    """The real assertion: the web app's tsconfig names its own dist dir only."""

    def test_the_web_tsconfig_names_no_other_dist_dir(self) -> None:
        text = (REPO_ROOT / _check.TSCONFIG).read_text(encoding="utf-8")

        found = _check.foreign_dist_dirs(_entries(text))

        assert found == [], (
            f"{_check.TSCONFIG} names a Next dist dir other than .next: {found}. "
            "`next build` appended them for the NEXT_DIST_DIR it built into (the E2E "
            "proof server builds into .next-e2e): delete those lines."
        )

    def test_the_reading_is_not_vacuous(self) -> None:
        """A reader returning nothing would make the assertion above true and empty."""
        text = (REPO_ROOT / _check.TSCONFIG).read_text(encoding="utf-8")

        entries = _entries(text)

        assert any(entry.startswith(f"{_check.DEFAULT_DIST_DIR}/") for entry in entries), entries


class TestRule:
    """Which entries name another dist dir, proven on the lines a build appends."""

    @pytest.mark.parametrize(
        "entry",
        [
            *_E2E_BUILD_LINES,
            ".next-e2e-md/types/**/*.ts",
            "./.next-public-screenshots/types/**/*.ts",
            ".next-world-preview\\dev\\types\\**\\*.ts",
        ],
    )
    def test_another_dist_dir_is_refused(self, entry: str) -> None:
        assert _check.foreign_dist_dirs([entry]) == [entry]

    @pytest.mark.parametrize(
        "entry",
        [
            ".next/types/**/*.ts",
            ".next/dev/types/**/*.ts",
            "./.next/types/**/*.ts",
            "next-env.d.ts",
            "next.config.ts",
            "src/**/*.tsx",
            "src/types/**/*.ts",
        ],
    )
    def test_the_default_dist_dir_and_the_sources_are_kept(self, entry: str) -> None:
        assert _check.foreign_dist_dirs([entry]) == []

    def test_the_refused_entries_keep_their_order(self) -> None:
        entries = ["src/**/*.ts", ".next-b/types/**/*.ts", ".next/types/**/*.ts", ".next-a/x"]

        assert _check.foreign_dist_dirs(entries) == [".next-b/types/**/*.ts", ".next-a/x"]

    def test_a_build_into_another_dist_dir_is_caught_whole(self) -> None:
        assert _check.foreign_dist_dirs(_entries(_after_an_e2e_build(_CLEAN))) == list(
            _E2E_BUILD_LINES
        )


class TestJsonc:
    """The tsconfig is read as tsc reads it: comments and trailing commas allowed."""

    def test_comments_and_trailing_commas_are_read(self) -> None:
        text = (
            "{\n"
            "  // a line comment\n"
            '  "include": ["a", /* inline */ "b",],\n'
            "  /* a block\n     comment */\n"
            '  "exclude": ["c"], // trailing\n'
            "}\n"
        )

        assert _check.parse_jsonc(text) == {"include": ["a", "b"], "exclude": ["c"]}

    def test_comment_markers_inside_a_string_are_text(self) -> None:
        text = '{"a": "https://example.test//x", "b": "/* not a comment */"}'

        assert _check.parse_jsonc(text) == {
            "a": "https://example.test//x",
            "b": "/* not a comment */",
        }

    def test_an_escaped_quote_does_not_end_a_string(self) -> None:
        text = '{"a": "say \\"hi\\", // still text",}'

        assert _check.parse_jsonc(text) == {"a": 'say "hi", // still text'}

    def test_a_comma_inside_a_string_is_text(self) -> None:
        assert _check.parse_jsonc('{"a": "x,]", "b": [1,],}') == {"a": "x,]", "b": [1]}

    def test_a_byte_order_mark_is_ignored(self) -> None:
        assert _check.parse_jsonc('﻿{"include": []}') == {"include": []}

    @pytest.mark.parametrize(
        "text",
        ['{"a": "x}', "{ /* never closed }", "{ a: 1 }", '{"a": 1} trailing'],
    )
    def test_a_text_that_is_not_a_tsconfig_is_refused(self, text: str) -> None:
        with pytest.raises(_check.TsconfigError):
            _check.parse_jsonc(text)


class TestInclude:
    """What ``include`` a tsconfig writes, and what is not a tsconfig."""

    def test_no_include_means_no_entry(self) -> None:
        assert _check.include_entries({"compilerOptions": {}}) == []

    @pytest.mark.parametrize(
        "config",
        [["include"], {"include": "src/**/*.ts"}, {"include": ["src/**/*.ts", 3]}],
    )
    def test_a_malformed_include_is_refused(self, config: object) -> None:
        with pytest.raises(_check.TsconfigError):
            _check.include_entries(config)


def _write(root: Path, text: str) -> None:
    path = root / _check.TSCONFIG
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway repository whose index holds a clean tsconfig."""
    isolate_from_the_running_repository(monkeypatch)
    run_git(tmp_path, "init", "-q")
    _write(tmp_path, _CLEAN)
    run_git(tmp_path, "add", _check.TSCONFIG)
    return tmp_path


class TestStaged:
    """The file a commit carries is judged, never the working copy."""

    def test_a_clean_index_passes(self, repo: Path) -> None:
        assert _check.main(["check", str(repo), "--staged"]) == 0

    def test_a_build_leftover_in_the_working_copy_alone_is_not_the_commits(
        self, repo: Path
    ) -> None:
        _write(repo, _after_an_e2e_build(_CLEAN))

        assert _check.main(["check", str(repo), "--staged"]) == 0
        assert _check.main(["check", str(repo)]) == 1

    def test_a_staged_build_leftover_is_refused_and_named(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write(repo, _after_an_e2e_build(_CLEAN))
        run_git(repo, "add", _check.TSCONFIG)
        _write(repo, _CLEAN)  # cleaned after staging: the commit still carries the lines

        assert _check.main(["check", str(repo), "--staged"]) == 1

        message = capsys.readouterr().err
        assert all(line in message for line in _E2E_BUILD_LINES), message
        assert f"git add {_check.TSCONFIG}" in message

    def test_a_file_missing_from_the_index_exits_two(self, repo: Path) -> None:
        run_git(repo, "rm", "-q", "--cached", _check.TSCONFIG)

        assert _check.main(["check", str(repo), "--staged"]) == 2

    def test_it_never_writes(self, repo: Path) -> None:
        dirty = _after_an_e2e_build(_CLEAN)
        _write(repo, dirty)
        run_git(repo, "add", _check.TSCONFIG)

        assert _check.main(["check", str(repo), "--staged"]) == 1
        assert (repo / _check.TSCONFIG).read_text(encoding="utf-8") == dirty


class TestThePreCommitHook:
    """The real hook, end to end: a commit of the tsconfig is judged on its own index."""

    @pytest.fixture
    def hooked(self, repo: Path) -> Path:
        hooks = repo / ".github" / "hooks"
        hooks.mkdir(parents=True)
        shutil.copy(HOOK_PATH, hooks / "pre-commit")
        (hooks / "pre-commit").chmod(0o755)
        audit = repo / "scripts" / "audit"
        audit.mkdir(parents=True)
        shutil.copy(CHECK_PATH, audit / "tsconfig_dist_dirs.py")
        (repo / "notes.md").write_text("a note\n", encoding="utf-8", newline="\n")
        run_git(repo, "add", ".")
        self._commit(repo, "--no-verify", "-m", "baseline")
        run_git(repo, "config", "core.hooksPath", ".github/hooks")
        return repo

    @staticmethod
    def _commit(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = isolated_git_env(
            {"PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
        )
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    def test_a_build_leftover_committed_is_refused(self, hooked: Path) -> None:
        _write(hooked, _after_an_e2e_build(_CLEAN))
        run_git(hooked, "add", _check.TSCONFIG)

        result = self._commit(hooked, "-m", "proof")

        output = result.stdout + result.stderr
        assert result.returncode == 1, output
        assert _E2E_BUILD_LINES[0] in output

    def test_a_clean_tsconfig_is_committed(self, hooked: Path) -> None:
        _write(hooked, _CLEAN.replace('"src/**/*.ts",', '"src/**/*.ts",\n    "src/**/*.tsx",'))
        run_git(hooked, "add", _check.TSCONFIG)

        result = self._commit(hooked, "-m", "sources")

        assert result.returncode == 0, result.stdout + result.stderr

    def test_commit_all_is_judged_on_its_own_index(self, hooked: Path) -> None:
        """`git commit -a`: nothing staged beforehand, the check must still see the file."""
        _write(hooked, _after_an_e2e_build(_CLEAN))

        result = self._commit(hooked, "-a", "-m", "all")

        assert result.returncode == 1, result.stdout + result.stderr

    def test_a_commit_leaving_the_tsconfig_out_skips_the_check(self, hooked: Path) -> None:
        _write(hooked, _after_an_e2e_build(_CLEAN))
        (hooked / "notes.md").write_text("another note\n", encoding="utf-8", newline="\n")
        run_git(hooked, "add", "notes.md")

        result = self._commit(hooked, "-m", "note")

        output = result.stdout + result.stderr
        assert result.returncode == 0, output
        assert "skipping its dist-dir check" in output


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
