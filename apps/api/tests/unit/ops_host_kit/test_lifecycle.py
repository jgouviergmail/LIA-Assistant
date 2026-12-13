"""A run's whole life on a host: real processes, the real lock, a runner really detached.

The gate answers at once and goes; the runner goes on without it, holds the
lock for as long as it lives, and leaves a verdict. These are the properties
the feature rests on — an action may restart LIA itself, and its answer must
still be there — and they are the kernel's: they are proven with real
processes, on the platform the kit runs on.
"""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from lia_ops import PROTOCOL, gate, lock

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(
        sys.platform == "win32",
        reason="flock and session-detached processes are POSIX: the kit runs on a Linux host",
    ),
]

_FAKE = Path(__file__).with_name("fake_claude.py")
_TOKEN = "sk-ant-oat01-" + "G" * 40
_RUNS = [f"{index}d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a0{index}" for index in range(1, 6)]
_WAIT_SECONDS = 30


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A host whose ``claude`` on the search path is the stand-in."""
    shims = tmp_path / "shims"
    shims.mkdir()
    shim = shims / "claude"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{_FAKE}" "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    state = tmp_path / "state"
    state.mkdir()
    return state


def _ask(root: Path, *words: str, body: Any = None) -> list[dict[str, Any]]:
    out = io.StringIO()
    text = json.dumps(body) if body is not None else ""
    gate.main(list(words), stdin=io.StringIO(text), stdout=out, environ=dict(os.environ), root=root)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _credential() -> dict[str, str]:
    return {"kind": "oauth_token", "value": _TOKEN}


def _task(run_id: str, script: dict[str, Any], **changes: Any) -> dict[str, Any]:
    body = {
        "protocol": PROTOCOL,
        "run_id": run_id,
        "prompt": json.dumps(script),
        "model": "sonnet",
        "timeout_seconds": 60,
        "session": {"id": run_id, "resume": False},
        "credential": _credential(),
    }
    body.update(changes)
    return body


def _self_test(root: Path, run_id: str) -> dict[str, Any]:
    body = {"protocol": PROTOCOL, "run_id": run_id, "model": "haiku", "credential": _credential()}
    assert _ask(root, "selftest", body=body) == [{"t": "started", "run_id": run_id}]
    return _ask(root, "follow", run_id, "0")[-1]


def _runner_pids(root: Path) -> list[int]:
    """The detached runners of this state directory, read from the process table."""
    pids = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            words = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if str(root).encode() in words and any(word.endswith(b"lia-ops-run") for word in words):
            pids.append(int(entry.name))
    return pids


def _wait_until(condition: Any) -> None:
    deadline = time.monotonic() + _WAIT_SECONDS
    while not condition():
        assert time.monotonic() < deadline, "the condition never held"
        time.sleep(0.05)


class TestTheLock:
    def test_one_holder_at_a_time(self, tmp_path: Path) -> None:
        path = tmp_path / "run.lock"

        first = lock.acquire(path)

        assert first is not None and lock.held(path)
        assert lock.acquire(path) is None
        os.close(first)
        assert not lock.held(path)

    def test_a_process_that_inherited_it_holds_it_until_it_ends(self, tmp_path: Path) -> None:
        """The gate closes its copy and leaves: the runner's copy is the lock."""
        path = tmp_path / "run.lock"
        descriptor = lock.acquire(path)
        assert descriptor is not None
        child = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE,
            pass_fds=(descriptor,),
        )
        os.close(descriptor)

        assert lock.held(path), "held by the child alone"
        child.communicate(b"")
        assert not lock.held(path), "released by its end, with nothing to clean"

    def test_a_killed_holder_leaves_nothing_behind(self, tmp_path: Path) -> None:
        path = tmp_path / "run.lock"
        descriptor = lock.acquire(path)
        assert descriptor is not None
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(600)"], pass_fds=(descriptor,)
        )
        os.close(descriptor)

        child.send_signal(signal.SIGKILL)
        child.wait()

        assert not lock.held(path)


class TestARunsLife:
    def test_no_run_before_the_self_test_then_runs_once_it_passed(self, host: Path) -> None:
        refused = _ask(host, "start", body=_task(_RUNS[0], {"calls": [{"command": "docker ps"}]}))
        assert refused == [{"t": "error", "code": "selftest_required"}]

        verdict = _self_test(host, _RUNS[1])

        assert verdict["selftest"]["passed"] is True, verdict
        (info,) = _ask(host, "info")
        assert info["ready"] is True and info["busy"] is False
        started = _ask(host, "start", body=_task(_RUNS[0], {"calls": [{"command": "docker ps"}]}))
        assert started == [{"t": "started", "run_id": _RUNS[0]}]
        answer = _ask(host, "follow", _RUNS[0], "0")
        assert [event["t"] for event in answer] == ["started", "command", "verdict"]
        assert answer[-1]["status"] == "succeeded" and answer[-1]["run_id"] == _RUNS[0]

    def test_the_gate_answers_at_once_and_the_run_goes_on_without_it(self, host: Path) -> None:
        _self_test(host, _RUNS[1])
        script = {"sleep": 2, "calls": [{"command": "docker ps"}], "report": "Still here."}
        asked = time.monotonic()

        started = _ask(host, "start", body=_task(_RUNS[0], script))

        assert started == [{"t": "started", "run_id": _RUNS[0]}]
        assert time.monotonic() - asked < 1.5, "the gate did not wait for the run"
        assert _ask(host, "result", _RUNS[0]) == [{"t": "pending"}]
        assert _ask(host, "info")[0]["busy"] is True
        busy = _ask(host, "start", body=_task(_RUNS[2], {"calls": []}))
        assert busy == [{"t": "error", "code": "busy"}]
        again = _ask(host, "start", body=_task(_RUNS[0], script))
        assert again == [{"t": "error", "code": "run_exists"}]
        verdict = _ask(host, "follow", _RUNS[0], "0")[-1]
        assert verdict["status"] == "succeeded" and verdict["report"] == "Still here."
        _wait_until(lambda: not _ask(host, "info")[0]["busy"])

    def test_a_follower_that_comes_back_resumes_where_it_left(self, host: Path) -> None:
        _self_test(host, _RUNS[1])
        script = {"calls": [{"command": "docker ps"}, {"command": "df -h"}]}
        _ask(host, "start", body=_task(_RUNS[0], script))
        whole = _ask(host, "follow", _RUNS[0], "0")

        resumed = _ask(host, "follow", _RUNS[0], "2")

        assert [event["t"] for event in whole] == ["started", "command", "command", "verdict"]
        assert resumed == whole[2:]

    def test_a_runner_that_dies_leaves_a_run_that_is_said_interrupted(self, host: Path) -> None:
        _self_test(host, _RUNS[1])
        script = {"sleep": 4, "calls": [{"command": "docker ps"}]}
        _ask(host, "start", body=_task(_RUNS[0], script))
        _wait_until(lambda: _runner_pids(host))

        for pid in _runner_pids(host):
            os.kill(pid, signal.SIGKILL)
        _wait_until(lambda: not lock.held(host / "run.lock"))

        (verdict,) = _ask(host, "result", _RUNS[0])
        assert (verdict["status"], verdict["error_code"]) == ("failed", "interrupted")
        assert _ask(host, "start", body=_task(_RUNS[2], {"calls": []})) == [
            {"t": "started", "run_id": _RUNS[2]}
        ], "the host is free again"
        _ask(host, "follow", _RUNS[2], "0")

    def test_nothing_the_run_left_on_the_host_holds_the_credential(self, host: Path) -> None:
        _self_test(host, _RUNS[1])
        leak = "show-what-a-tool-can-read"
        script = {"calls": [{"command": leak}], "report": "It is {env:CLAUDE_CODE_OAUTH_TOKEN}."}
        _ask(host, "start", body=_task(_RUNS[0], script, approved=[leak]))

        verdict = _ask(host, "follow", _RUNS[0], "0")[-1]

        assert verdict["report"] == "It is [REDACTED]."
        for path in host.rglob("*"):
            if path.is_file():
                assert _TOKEN.encode() not in path.read_bytes(), path
