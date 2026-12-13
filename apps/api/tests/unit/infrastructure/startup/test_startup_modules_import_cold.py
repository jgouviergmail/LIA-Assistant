"""The lifespan modules the tools' window touches import in a fresh interpreter.

The decorator's module (``domains/agents/utils/rate_limiting``) imports the tools
package, whose ``__init__`` imports every tool module, each importing the decorator:
entered through the decorator first, that cycle raises ``ImportError`` on a
partially initialised module. The suite never sees it, its conftest having imported
the application already; the lifespan did, once ``startup/caches`` installed the
shared window by importing the decorator — measured in the dev container on
2026-12-13, the application booting only because ``main`` imported the tools first.
The window now lives apart (``infrastructure/rate_limiting/tool_window``, ADR-017
amendment 2026-12-13); this proves the consequence, one fresh interpreter per module.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

API_ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize(
    "module", ["src.infrastructure.startup.caches", "src.infrastructure.startup.shutdown"]
)
def test_a_lifespan_module_imports_in_a_fresh_interpreter(module: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        cwd=API_ROOT,
        env={**os.environ},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    assert completed.returncode == 0, f"{module} does not import cold:\n{completed.stderr[-3000:]}"
