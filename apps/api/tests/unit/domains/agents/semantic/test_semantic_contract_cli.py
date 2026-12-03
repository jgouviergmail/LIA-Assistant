"""Production baseline and shrink-only writes through the real audit boundary."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[7]


def test_production_debt_passes_in_fresh_process_with_hostile_deployment_settings() -> None:
    environment = dict(os.environ)
    environment["CONTACTS_TOOL_DEFAULT_MAX_RESULTS"] = "invalid-deployment-value"
    environment["SUPPORTED_LANGUAGES"] = "not-json"
    process = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "scripts/audit/semantic_contracts.py"),
            "--check",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert result["fields"] > 0
    assert result["errors"] == []
    assert not process.stderr
