"""The e-mail content generation and its readers import FIRST in a fresh interpreter (2026-11-25).

``agents/tools/__init__.py`` imported ``emails_tools`` eagerly, and ``emails_tools`` imports
``emails.content_generation``, which imports this very package's modules (``exceptions``,
``output``, ``runtime_helpers``). When ``content_generation`` came first (a script, a worker, a
guard walking schemas), it re-entered itself half-built: ``ImportError``. The application only
worked because it imports the tools first. Nobody imported the e-mail tools from the package:
the tool registry imports ``emails_tools`` by its own path, so the package no longer does.
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "module",
    [
        "src.domains.agents.emails.content_generation",
        "src.domains.tool_assists.schemas",
        "src.domains.tool_assists.mail",
    ],
)
def test_imports_first_in_a_fresh_interpreter(module: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        cwd=Path(__file__).parents[5],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
