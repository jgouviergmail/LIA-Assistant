"""Self-test for the F028 unit-suite no-network guard (see ``conftest.py``)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

import pytest

from tests.unit import conftest as unit_conftest


@pytest.mark.parametrize("method", ["connect", "connect_ex"])
def test_external_socket_connection_is_blocked(tmp_path: Path, method: str) -> None:
    """The real guard refuses both socket APIs and fails the child test run."""
    result = _run_probe(tmp_path, method, swallow=False)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "UnitTestNetworkError" in result.stdout + result.stderr


def test_loopback_is_allowed_through_the_guard() -> None:
    """Loopback stays permitted (in-process TestClient lifespans, dev DB/Redis).

    We don't require a listener — a refused/failed loopback connect is fine; the
    point is the guard must NOT raise ``UnitTestNetworkError`` for 127.0.0.1.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.05)
        # Refusal is allowed; a guard denial also fails the fixture's teardown.
        with suppress(OSError):
            sock.connect(("127.0.0.1", 65500))  # likely nothing listening


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("127.0.0.1", True),
        ("127.4.5.6", True),
        ("::1", True),
        ("127.external.invalid", False),
        ("198.51.100.1", False),
    ],
)
def test_loopback_policy_validates_an_address_not_a_hostname_prefix(host: str, local: bool) -> None:
    assert unit_conftest._is_local((host, 80)) is local


def test_guard_is_active_by_default() -> None:
    """Outside a ``real_io`` marker, the connect method is the guard, not the real one."""
    assert socket.socket.connect is not unit_conftest._REAL_CONNECT


@pytest.mark.real_io
def test_real_io_marker_opts_out() -> None:
    """A ``real_io``-marked test keeps the genuine socket implementation."""
    assert socket.socket.connect is unit_conftest._REAL_CONNECT


@pytest.mark.parametrize("method", ["connect", "connect_ex"])
def test_a_swallowed_connection_refusal_still_fails_the_actual_pytest_run(
    tmp_path: Path, method: str
) -> None:
    """An application's broad error net cannot turn forbidden I/O into a green test."""
    result = _run_probe(tmp_path, method, swallow=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "forbidden external connection" in result.stdout + result.stderr


def _run_probe(tmp_path: Path, method: str, *, swallow: bool) -> subprocess.CompletedProcess[str]:
    """Execute the actual fixture in an isolated pytest process, including its teardown."""
    (tmp_path / "conftest.py").write_text(
        "from tests.unit.conftest import _forbid_real_network\n", encoding="utf-8"
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_attempt.py").write_text(
        "import contextlib\nimport socket\n\n"
        "def test_attempt():\n"
        "    with socket.socket() as sock:\n"
        "        sock.settimeout(0.01)\n"
        f"        with contextlib.{'suppress(OSError)' if swallow else 'nullcontext()'}:\n"
        f"            sock.{method}(('203.0.113.1', 80))\n",
        encoding="utf-8",
    )
    environment = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
