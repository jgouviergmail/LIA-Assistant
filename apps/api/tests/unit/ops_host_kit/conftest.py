"""The host kit lives outside the API's source tree: put it on the import path.

``infrastructure/claude-cli/host/`` is installed root-owned on the host the
Claude CLI runs on (``install.sh``). It is standard-library Python with no
dependency on the API, tested here because this is where the repository's
Python tests run.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests._repo_paths import repo_root_or_skip

_KIT = repo_root_or_skip() / "infrastructure" / "claude-cli" / "host"

if str(_KIT) not in sys.path:
    sys.path.insert(0, str(_KIT))


@pytest.fixture(scope="session")
def kit_dir() -> Path:
    """The kit's source directory."""
    return _KIT


@pytest.fixture(autouse=True)
def _a_child_python_needs_its_system_root(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """On Windows an interpreter does not start without ``SYSTEMROOT``.

    The kit hands its children named variables only, and a Linux host has no
    such variable: the developer's machine gets it here, never in the kit.
    """
    if sys.platform == "win32":
        from lia_ops import cli

        monkeypatch.setattr(cli, "_PASSTHROUGH", (*cli._PASSTHROUGH, "SYSTEMROOT"))
    yield
