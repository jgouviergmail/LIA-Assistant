"""The daily report shows the application's real errors, and only those.

Measured on production, 2026-12-26: the report announced « 4 erreur(s) » that
were info lines carrying `critical_path_length`, while the filter meant to
remove such noise hid 44 of the 50 real errors of the night. The report is run
here as logwatch runs it, with a `docker` that answers from canned logs.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
SCRIPT = REPO_ROOT / "infrastructure" / "logwatch" / "scripts" / "services" / "docker-lia"

FAKE_DOCKER = """#!/bin/bash
case "$1" in
    ps) case "$*" in *State*) echo "lia-api-prod|Up 3 hours (healthy)|running" ;; esac ;;
    logs) cat "$FAKE_LOGS/${!#}.log" 2>/dev/null ;;
esac
"""

#: The line the old search took for an error.
INFO_LINE = {
    "level": "info",
    "event": "dependency_graph_analyzed",
    "critical_path_length": 3,
    "timestamp": "2026-12-26T06:35:00Z",
}
#: The line the old filter hid: « errors », then a zero in the timestamp.
HIDDEN_ERROR = {
    "level": "error",
    "event": "Failed to export traces: errors resolving tempo",
    "timestamp": "2026-12-26T02:30:00Z",
}


def _bash() -> str:
    """Git's own bash on Windows (a bare `bash` may be the WSL launcher)."""
    if os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("bash")
    assert found is not None, "bash is required to run the report's scripts"
    return found


def _report(tmp_path: Path, api_lines: list[str]) -> str:
    """Run the service over ``api_lines`` and return its errors section."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    python = Path(sys.executable).as_posix()
    for name, body in {
        "docker": FAKE_DOCKER,
        "python3": f'#!/bin/bash\nexec "{python}" "$@"\n',
    }.items():
        tool = binaries / name
        tool.write_text(body, encoding="utf-8", newline="\n")
        tool.chmod(0o755)
    logs = "".join(f"{line}\n" for line in api_lines)
    (tmp_path / "lia-api-prod.log").write_text(logs, encoding="utf-8", newline="\n")
    done = subprocess.run(
        [_bash(), SCRIPT.as_posix()],
        env={
            **os.environ,
            "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOGS": tmp_path.as_posix(),
            "LOGWATCH_DETAIL_LEVEL": "10",
        },
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )
    return done.stdout.split("=== ERREURS APPLICATIVES")[1].split("=== HEALTH CHECKS")[0]


def test_a_word_inside_an_info_line_is_not_an_error(tmp_path: Path) -> None:
    section = _report(tmp_path, [json.dumps(INFO_LINE)])

    assert "Aucune erreur applicative" in section
    assert "dependency_graph_analyzed" not in section


def test_a_real_error_is_shown_whatever_else_its_line_holds(tmp_path: Path) -> None:
    section = _report(tmp_path, [json.dumps(INFO_LINE), json.dumps(HIDDEN_ERROR)])

    assert "lia-api-prod (1 erreur(s))" in section
    assert "[error] Failed to export traces: errors resolving tempo" in section


@pytest.mark.parametrize(
    "line",
    [
        "Traceback (most recent call last):",
        "FATAL ERROR: Reached heap limit Allocation failed",
        "CRITICAL:root:the worker stopped",
        '{"level":"critical","event":"startup_failed"}',
    ],
)
def test_a_crash_is_read_even_without_a_level(tmp_path: Path, line: str) -> None:
    assert "lia-api-prod (1 erreur(s))" in _report(tmp_path, [line])


def test_the_count_is_exact_and_the_cut_is_stated(tmp_path: Path) -> None:
    lines = [json.dumps({"level": "error", "event": f"failure_{n:02d}"}) for n in range(1, 21)]

    section = _report(tmp_path, lines)

    assert "lia-api-prod (20 erreur(s), les 15 dernieres)" in section
    assert "failure_05" not in section
    assert "failure_06" in section
    assert "failure_20" in section


def test_an_error_takes_one_bounded_line(tmp_path: Path) -> None:
    event = "Exception in ASGI application\n" + "x" * 400

    section = _report(tmp_path, [json.dumps({"level": "error", "event": event})])

    shown = [line for line in section.splitlines() if "Exception in ASGI" in line]
    assert len(shown) == 1
    assert "Exception in ASGI application xxx" in shown[0]
    assert len(shown[0]) < 230
