"""The gate: the ONE entry of the kit, for a forced SSH command or a local call.

Whoever holds LIA's key can ask the host for exactly these verbs and nothing
else: no shell, no path, no option. Every answer is a line of JSON; a refusal
carries a code, never the content that was refused.
"""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from lia_ops import PROTOCOL, gate, kit_fingerprint
from lia_ops.request import LIMITS
from lia_ops.runs import RunStore

pytestmark = pytest.mark.unit

_FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]
_RUN = "0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_OLD = "1d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02"
_TOKEN = "sk-ant-oat01-" + "F" * 40


def _ask(
    root: Path, *words: str, body: Any = None, environ: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    text = body if isinstance(body, str) else json.dumps(body) if body is not None else ""
    out = io.StringIO()
    status = gate.main(
        list(words),
        stdin=io.StringIO(text),
        stdout=out,
        environ={**os.environ, **(environ or {})},
        root=root,
    )
    assert status == 0
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _task(**changes: Any) -> dict[str, Any]:
    body = {
        "protocol": PROTOCOL,
        "run_id": _RUN,
        "prompt": json.dumps({"calls": [{"command": "docker ps"}]}),
        "model": "sonnet",
        "timeout_seconds": 60,
        "session": {"id": _RUN, "resume": False},
        "credential": {"kind": "oauth_token", "value": _TOKEN},
    }
    body.update(changes)
    return body


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A host whose CLI is the stand-in, whose self-test passed, and whose lock is free."""
    monkeypatch.setattr(gate, "find_cli", lambda: list(_FAKE))
    monkeypatch.setattr(gate.lock, "held", lambda path: False)
    monkeypatch.setattr(gate.lock, "acquire", lambda path: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(gate.time, "sleep", lambda seconds: None)
    RunStore(tmp_path).write_selftest(_proof())
    return tmp_path


def _proof(**changes: Any) -> dict[str, Any]:
    """A self-test this kit passed on the stand-in CLI, as the host keeps it."""
    return {"passed": True, "cli_version": "9.9.9", "kit": kit_fingerprint(), **changes}


@pytest.fixture
def spawned(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Runners the gate asked for, instead of starting them."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        gate,
        "_spawn_runner",
        lambda kind, text, descriptor, store, environ: calls.append((kind, text)),
    )
    return calls


class TestWhatTheGateAccepts:
    @pytest.mark.parametrize(
        "words",
        [
            [],
            ["shell"],
            ["info", "extra"],
            ["follow", _RUN],
            ["follow", "../../etc/passwd", "0"],
            ["follow", _RUN, "-1"],
            ["follow", _RUN, "zero"],
            ["result"],
            ["cli-update", "latest; reboot"],
            ["cli-update", "2.1.300", "extra"],
            ["start", "--help"],
        ],
    )
    def test_anything_but_a_verb_and_its_arguments_is_refused(
        self, host: Path, words: list[str]
    ) -> None:
        assert _ask(host, *words) == [{"t": "error", "code": "bad_request"}]

    def test_a_forced_command_reads_its_verb_from_the_connection(self, host: Path) -> None:
        """Under sshd's ``ForceCommand`` the request is what the client asked to run."""
        answer = _ask(host, environ={"SSH_ORIGINAL_COMMAND": f"result {_RUN}"})

        assert answer == [{"t": "error", "code": "unknown_run"}]

    def test_the_connections_request_never_overrides_the_command_line(self, host: Path) -> None:
        answer = _ask(host, "result", _RUN, environ={"SSH_ORIGINAL_COMMAND": "info"})

        assert answer[0]["code"] == "unknown_run"

    def test_a_failure_of_the_gate_itself_is_an_answer_too(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _broken(*_: object, **__: object) -> None:
            raise RuntimeError("unforeseen")

        monkeypatch.setattr(gate, "_info", _broken)
        out = io.StringIO()

        status = gate.main(
            ["info"], stdin=io.StringIO(""), stdout=out, environ=dict(os.environ), root=host
        )

        assert status == 1
        assert json.loads(out.getvalue()) == {"t": "error", "code": "gate_failed"}


class TestInfo:
    def test_it_publishes_what_the_kit_enforces(self, host: Path) -> None:
        (info,) = _ask(host, "info")

        assert info["t"] == "info" and info["protocol"] == PROTOCOL
        assert info["cli_version"] == "9.9.9"
        assert (
            info["pinned_cli_version"]
            == gate.PINNED_CLI_VERSION_PATH.read_text(encoding="utf-8").strip()
        )
        assert info["kit"] == kit_fingerprint()
        assert info["selftest"] == _proof()
        assert info["ready"] is True and info["busy"] is False
        assert info["limits"] == LIMITS
        # R60: what runs with no approval is what the kit's read judge reads.
        assert "docker" in info["policy"]["read_allow"]
        assert {"id", "why"} == set(info["policy"]["hard"][0])

    def test_a_host_with_no_cli_says_so(self, host: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate, "find_cli", lambda: None)

        (info,) = _ask(host, "info")

        assert info["cli_version"] is None and info["ready"] is False

    @pytest.mark.parametrize("stale", [{"cli_version": "9.9.8"}, {"kit": "the-kit-before"}])
    def test_a_self_test_passed_on_another_cli_or_by_another_kit_is_not_this_ones(
        self, host: Path, stale: dict[str, str]
    ) -> None:
        RunStore(host).write_selftest(_proof(**stale))

        (info,) = _ask(host, "info")

        assert info["ready"] is False

    def test_a_proof_kept_before_kits_were_named_is_no_proof(self, host: Path) -> None:
        """A host proven by an earlier kit keeps a record with no kit in it: it runs its test again."""
        RunStore(host).write_selftest({"passed": True, "cli_version": "9.9.9"})

        (info,) = _ask(host, "info")

        assert info["ready"] is False


class TestStart:
    def test_a_valid_request_starts_a_detached_runner(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        body = _task()

        assert _ask(host, "start", body=body) == [{"t": "started", "run_id": _RUN}]
        assert spawned == [("task", json.dumps(body))]
        assert RunStore(host).exists(_RUN)

    def test_a_refused_request_names_its_field_and_starts_nothing(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        (answer,) = _ask(host, "start", body=_task(timeout_seconds=5))

        assert answer == {
            "t": "error",
            "code": "invalid_request",
            "field": "timeout_seconds",
        }
        assert spawned == [] and not RunStore(host).exists(_RUN)

    def test_a_refusal_never_repeats_what_it_refused(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        (answer,) = _ask(host, "start", body=_task(approved=["docker volume rm lia_data"]))

        assert answer["field"] == "approved"
        assert "lia_data" not in json.dumps(answer) and _TOKEN not in json.dumps(answer)

    def test_another_protocol_is_refused(self, host: Path, spawned: list[tuple[str, str]]) -> None:
        (answer,) = _ask(host, "start", body=_task(protocol=PROTOCOL + 1))

        assert answer["code"] == "protocol_mismatch" and spawned == []

    def test_no_cli_no_run(
        self, host: Path, spawned: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(gate, "find_cli", lambda: None)

        assert _ask(host, "start", body=_task()) == [{"t": "error", "code": "cli_missing"}]

    def test_no_run_on_a_cli_that_has_not_passed_its_self_test(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        RunStore(host).write_selftest({"passed": False, "cli_version": "9.9.9"})

        assert _ask(host, "start", body=_task()) == [{"t": "error", "code": "selftest_required"}]
        assert spawned == []

    def test_the_same_run_asked_twice_is_started_once(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        """A start whose answer was lost is asked again: the run is not doubled."""
        _ask(host, "start", body=_task())

        assert _ask(host, "start", body=_task()) == [{"t": "error", "code": "run_exists"}]
        assert len(spawned) == 1

    def test_a_start_asked_again_while_its_run_is_going_says_the_run_exists_not_busy(
        self, host: Path, spawned: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """LIA asks again when the first answer was lost — while the run holds the host. Told
        « busy », it would close as failed a run that is running; told « it exists », it follows it.
        """
        _ask(host, "start", body=_task())
        monkeypatch.setattr(gate.lock, "acquire", lambda path: None)

        assert _ask(host, "start", body=_task()) == [{"t": "error", "code": "run_exists"}]
        assert len(spawned) == 1

    def test_one_run_at_a_time(
        self, host: Path, spawned: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(gate.lock, "acquire", lambda path: None)

        assert _ask(host, "start", body=_task()) == [{"t": "error", "code": "busy"}]
        assert spawned == [] and not RunStore(host).exists(_RUN)

    def test_a_run_that_died_without_a_verdict_is_settled_before_the_next_one(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        """The lock is free: whatever has no verdict is dead, and is said so once."""
        store = RunStore(host)
        store.create(_OLD)
        store.append_event(
            _OLD, {"t": "command", "command": "sudo reboot", "description": "Reboot"}
        )

        _ask(host, "start", body=_task())

        verdict = store.verdict(_OLD)
        assert verdict is not None
        assert (verdict["status"], verdict["error_code"]) == ("failed", "interrupted")
        assert verdict["commands"] == [
            {"command": "sudo reboot", "description": "Reboot", "outcome": "unknown"}
        ]

    def test_a_self_test_is_a_run_the_self_test_gate_does_not_stop(
        self, host: Path, spawned: list[tuple[str, str]]
    ) -> None:
        RunStore(host).write_selftest({"passed": False, "cli_version": "9.9.9"})
        body = {
            "protocol": PROTOCOL,
            "run_id": _RUN,
            "model": "haiku",
            "credential": {"kind": "oauth_token", "value": _TOKEN},
        }

        assert _ask(host, "selftest", body=body) == [{"t": "started", "run_id": _RUN}]
        assert spawned == [("selftest", json.dumps(body))]


class TestFollow:
    def test_a_settled_run_gives_its_progress_from_the_offset_then_its_verdict(
        self, host: Path
    ) -> None:
        store = RunStore(host)
        store.create(_RUN)
        for index in range(3):
            store.append_event(_RUN, {"t": "note", "text": f"step {index}"})
        store.write_verdict(_RUN, {"t": "verdict", "status": "succeeded", "run_id": _RUN})

        answer = _ask(host, "follow", _RUN, "1")

        assert answer == [
            {"t": "note", "text": "step 1"},
            {"t": "note", "text": "step 2"},
            {"t": "verdict", "status": "succeeded", "run_id": _RUN},
        ]

    def test_a_run_nobody_knows_is_said(self, host: Path) -> None:
        assert _ask(host, "follow", _RUN, "0") == [{"t": "error", "code": "unknown_run"}]

    def test_a_dead_run_is_settled_as_interrupted(self, host: Path) -> None:
        store = RunStore(host)
        store.create(_RUN)
        store.append_event(_RUN, {"t": "command", "command": "docker ps", "description": ""})

        answer = _ask(host, "follow", _RUN, "0")

        assert answer[0] == {"t": "command", "command": "docker ps", "description": ""}
        assert answer[-1]["error_code"] == "interrupted" and answer[-1]["run_id"] == _RUN
        assert store.verdict(_RUN) == answer[-1], "said once, then kept"

    def test_a_run_still_going_hands_back_where_to_resume(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(gate.lock, "held", lambda path: True)
        monkeypatch.setattr(gate, "FOLLOW_MAX_SECONDS", 0)
        store = RunStore(host)
        store.create(_RUN)
        store.append_event(_RUN, {"t": "note", "text": "working"})

        answer = _ask(host, "follow", _RUN, "0")

        assert answer == [{"t": "note", "text": "working"}, {"t": "more", "offset": 1}]
        assert store.verdict(_RUN) is None

    def test_a_verdict_written_between_two_looks_is_not_read_as_a_death(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The runner writes its verdict, then exits: the lock is free a moment before we look."""
        store = RunStore(host)
        store.create(_RUN)

        def _free_once_the_verdict_is_there(path: Path) -> bool:
            store.write_verdict(_RUN, {"t": "verdict", "status": "succeeded", "run_id": _RUN})
            return False

        monkeypatch.setattr(gate.lock, "held", _free_once_the_verdict_is_there)

        assert _ask(host, "follow", _RUN, "0")[-1]["status"] == "succeeded"


class TestResult:
    def test_a_verdict_is_given_whole(self, host: Path) -> None:
        store = RunStore(host)
        store.create(_RUN)
        store.write_verdict(_RUN, {"t": "verdict", "status": "succeeded", "run_id": _RUN})

        assert _ask(host, "result", _RUN) == [
            {"t": "verdict", "status": "succeeded", "run_id": _RUN}
        ]

    def test_a_run_still_going_is_pending(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(gate.lock, "held", lambda path: True)
        RunStore(host).create(_RUN)

        assert _ask(host, "result", _RUN) == [{"t": "pending"}]

    def test_a_dead_run_is_interrupted(self, host: Path) -> None:
        RunStore(host).create(_RUN)

        (answer,) = _ask(host, "result", _RUN)

        assert answer["error_code"] == "interrupted"


class TestCheck:
    def test_each_command_is_judged_against_the_hard_list(self, host: Path) -> None:
        body = {
            "protocol": PROTOCOL,
            "commands": ["docker restart lia-web-prod", "docker volume rm lia_data"],
        }

        (answer,) = _ask(host, "check", body=body)

        assert answer["t"] == "checked"
        assert answer["commands"][0] == {"hard": None}
        assert answer["commands"][1]["hard"]["id"] == "data-volume-destroy"
        assert "lia_data" not in json.dumps(answer), "an answer is positional, never an echo"

    def test_added_read_patterns_are_validated(self, host: Path) -> None:
        good = {"protocol": PROTOCOL, "extra_allow": ["Bash(sensors *)"]}
        bad = {"protocol": PROTOCOL, "extra_allow": ["Bash(*)"]}

        assert _ask(host, "check", body=good)[0]["extra_allow_valid"] is True
        assert _ask(host, "check", body=bad)[0]["extra_allow_valid"] is False

    @pytest.mark.parametrize(
        "body",
        ["not json", {"protocol": PROTOCOL, "commands": "docker ps"}, {"protocol": PROTOCOL + 1}],
    )
    def test_a_body_out_of_contract_is_refused(self, host: Path, body: Any) -> None:
        assert _ask(host, "check", body=body)[0]["t"] == "error"


class TestCliUpdate:
    def test_an_update_installs_the_newest_native_build_and_both_versions_are_stated(
        self, host: Path
    ) -> None:
        """Never the CLI's ``update``: on a CLI a package manager installed, it reinstalls
        through that manager. Measured 2026-12-08 on the development image (npm 12):
        « Successfully updated », exit 0, and a 500-byte launcher where the CLI was.
        ``install`` puts the native build in place whatever installed the CLI before."""
        (answer,) = _ask(host, "cli-update")

        assert answer["t"] == "cli_updated" and answer["ok"] is True
        assert (answer["before"], answer["after"]) == ("9.9.9", "9.9.9")
        assert answer["detail"] == "fake install latest"

    def test_a_named_version_is_installed(self, host: Path) -> None:
        (answer,) = _ask(host, "cli-update", "2.1.300")

        assert answer["ok"] is True and "install 2.1.300" in answer["detail"]

    def test_never_during_a_run(self, host: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate.lock, "acquire", lambda path: None)

        assert _ask(host, "cli-update") == [{"t": "error", "code": "busy"}]

    def test_no_cli_nothing_to_update(self, host: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate, "find_cli", lambda: None)

        assert _ask(host, "cli-update") == [{"t": "error", "code": "cli_missing"}]

    def test_an_update_that_leaves_a_cli_that_no_longer_starts_is_a_failure(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-08 in the development image: the CLI's own update printed
        « Successfully updated » and exited 0, and the CLI no longer started."""
        stated = iter(["9.9.9", None])
        monkeypatch.setattr(gate, "cli_version", lambda command, environ: next(stated))

        (answer,) = _ask(host, "cli-update")

        assert answer["t"] == "cli_updated" and answer["ok"] is False
        assert answer["code"] == "cli_unusable"
        assert (answer["before"], answer["after"]) == ("9.9.9", None)

    def test_an_update_the_cli_ended_on_an_error_says_so_with_its_code(
        self, host: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        failing = [sys.executable, "-c", "import sys; sys.exit(3)"]
        monkeypatch.setattr(gate, "find_cli", lambda: list(failing))
        monkeypatch.setattr(gate, "cli_version", lambda command, environ: "9.9.9")

        (answer,) = _ask(host, "cli-update")

        assert answer["ok"] is False and answer["code"] == "cli_error"
        assert (answer["before"], answer["after"]) == ("9.9.9", "9.9.9")

    def test_a_success_carries_no_failure_code(self, host: Path) -> None:
        (answer,) = _ask(host, "cli-update")

        assert answer["ok"] is True and "code" not in answer
