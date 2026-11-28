"""The actual baseline updater cannot turn a measured regression into an accepted ceiling."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("scenario", ["more_hotspots", "larger_maximum", "improvement", "missing"])
def test_updater_only_publishes_a_measured_non_regression(tmp_path: Path, scenario: str) -> None:
    script = tmp_path / "scripts" / "audit" / "measure_cc.py"
    script.parent.mkdir(parents=True)
    script.write_bytes((repo_root_or_skip() / "scripts/audit/measure_cc.py").read_bytes())
    source = tmp_path / "apps" / "api" / "src"
    source.mkdir(parents=True)
    # A real function with 15 independent branches has strict CC 16.
    (source / "case.py").write_text(
        "def case(value: int) -> int:\n"
        + "".join(f"    if value == {index}:\n        return {index}\n" for index in range(15))
        + "    return -1\n",
        encoding="utf-8",
    )
    baseline = source.parent / ".cc-baseline.json"
    limits = {
        "over": 0 if scenario == "more_hotspots" else 2,
        "max": 15 if scenario == "larger_maximum" else 17,
        "threshold": 15,
    }
    before = (json.dumps(limits) + "\n").encode()
    if scenario != "missing":
        baseline.write_bytes(before)
    result = subprocess.run(
        [sys.executable, str(script), "--update-ratchet"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if scenario == "improvement":
        assert result.returncode == 0, result.stdout + result.stderr
        written = json.loads(baseline.read_text(encoding="utf-8"))
        assert (written["over"], written["max"], written["threshold"]) == (1, 16, 15)
    else:
        assert result.returncode != 0, "The updater erased the evidence of a regression"
        if scenario == "missing":
            assert not baseline.exists()
        else:
            assert baseline.read_bytes() == before
