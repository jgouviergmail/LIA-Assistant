"""Every environment variable the code reads is documented in `.env.example`.

The check lived inline in the pre-commit hook alone, saw only the staged files
and refused the v3.6.0, v6.0.0 and v7.0.0 commits after the long gates. It is now
one instrument (`scripts/audit/env_example_refs.py`), run on every tracked file
by `task lint:hygiene` and called by the hook; these tests pin its reading on
fixtures, then hold the real repository to it.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

TOOL_PATH = repo_root_or_skip() / "scripts" / "audit" / "env_example_refs.py"


def _load_tool() -> ModuleType:
    if not TOOL_PATH.exists():
        pytest.skip("guard needs the full repository checkout (scripts/audit).")
    spec = importlib.util.spec_from_file_location("env_example_refs", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path: Path, files: dict[str, str], documented: str = "DOCUMENTED=1\n") -> Path:
    (tmp_path / ".env.example").write_text(documented, encoding="utf-8")
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_a_read_missing_from_the_template_is_reported(tmp_path: Path) -> None:
    tool = _load_tool()
    root = _repo(
        tmp_path,
        {
            "apps/api/src/reader.py": (
                'import os\nA = os.getenv("UNDOCUMENTED")\nB = os.environ.get("DOCUMENTED")\n'
            )
        },
    )
    assert tool.missing_names(["apps/api/src/reader.py"], root) == {
        "UNDOCUMENTED": ["apps/api/src/reader.py"]
    }


def test_a_constant_naming_the_variable_is_resolved_to_its_name(tmp_path: Path) -> None:
    tool = _load_tool()
    root = _repo(
        tmp_path,
        {
            "apps/api/src/core/names.py": 'SOME_ENV = "SOME_VARIABLE"\n',
            "apps/api/src/reader.py": "import os\nfrom os import environ\nV = environ.get(SOME_ENV)\n",
        },
    )
    assert set(tool.missing_names(["apps/api/src/reader.py"], root)) == {"SOME_VARIABLE"}


def test_every_form_of_read_counts_and_a_write_does_not(tmp_path: Path) -> None:
    tool = _load_tool()
    root = _repo(
        tmp_path,
        {
            "apps/api/src/core/names.py": 'MODULE_ENV = "VIA_MODULE"\n',
            "apps/api/src/reader.py": (
                "import os\n"
                "from os import environ, getenv\n"
                "from src.core import names\n"
                'A = environ["IMPORTED_SUBSCRIPT"]\n'
                'B = getenv("IMPORTED_GETENV")\n'
                'C = environ.get("IMPORTED_GET")\n'
                "D = os.environ.get(names.MODULE_ENV)\n"
                'os.environ["WRITTEN"] = "1"\n'
                'os.environ.setdefault("DEFAULTED", "1")\n'
                "E = os.environ.get(key)\n"
            ),
        },
    )
    assert set(tool.missing_names(["apps/api/src/reader.py"], root)) == {
        "IMPORTED_SUBSCRIPT",
        "IMPORTED_GETENV",
        "IMPORTED_GET",
        "VIA_MODULE",
    }


def test_a_source_the_ast_cannot_parse_is_still_read(tmp_path: Path) -> None:
    tool = _load_tool()
    root = _repo(
        tmp_path, {"apps/api/src/broken.py": 'import os\nV = os.getenv("STILL_READ")\ndef (:\n'}
    )
    assert set(tool.missing_names(["apps/api/src/broken.py"], root)) == {"STILL_READ"}


def test_a_constant_nobody_declares_is_reported_under_its_identifier(tmp_path: Path) -> None:
    tool = _load_tool()
    root = _repo(tmp_path, {"apps/api/src/reader.py": "import os\nV = os.environ[UNKNOWN_ENV]\n"})
    assert set(tool.missing_names(["apps/api/src/reader.py"], root)) == {"UNKNOWN_ENV"}


@pytest.mark.parametrize(
    "location",
    [
        "apps/api/alembic/versions/2026_01_01_0000-abc_migration.py",
        "apps/api/tests/unit/test_reader.py",
        "apps/api/scripts/voice/probe_provider.py",
        "scripts/audit/some_instrument.py",
        "apps/api/src/infrastructure/browser/server.py",
        "infrastructure/claude-cli/host/lia_ops/hook.py",
    ],
)
def test_a_location_whose_environment_is_not_the_instances_is_not_scanned(
    tmp_path: Path, location: str
) -> None:
    tool = _load_tool()
    root = _repo(tmp_path, {location: 'import os\nV = os.getenv("UNDOCUMENTED")\n'})
    assert tool.excluded_location(location)
    assert tool.missing_names([location], root) == {}


def test_every_excluded_location_and_name_says_why() -> None:
    tool = _load_tool()
    for pattern, reason in (*tool.EXCLUDED_LOCATIONS, *tool.EXCLUDED_NAMES):
        assert pattern and len(reason) > 20, pattern


@pytest.mark.parametrize("name", ["LIA_KEY_BRAVE", "VOICE_RELAY_GOLDEN_WRITE", "GITHUB_TOKEN"])
def test_a_name_that_is_never_configuration_is_not_reported(tmp_path: Path, name: str) -> None:
    tool = _load_tool()
    root = _repo(tmp_path, {"apps/api/src/reader.py": f'import os\nV = os.getenv("{name}")\n'})
    assert tool.missing_names(["apps/api/src/reader.py"], root) == {}


def test_the_repository_documents_every_variable_it_reads() -> None:
    tool = _load_tool()
    missing = tool.missing_names(tool.tracked_python_files())
    assert missing == {}, (
        "Variables read by the code but missing from .env.example; add each with its default, "
        "or declare a location whose environment is not the instance's: "
        f"{missing}"
    )
