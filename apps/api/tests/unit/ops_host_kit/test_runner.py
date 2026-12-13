"""One run, end to end, against a stand-in CLI that replays the measured contract.

The real hook runs as a real subprocess of the stand-in, with the real policy:
what is proven here is the chain the host runs — command line, environment,
hook, stream, verdict, what stays on disk — everything but the vendor's binary,
which the kit's self-test proves on the host.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from lia_ops import runner
from lia_ops.policy import load_policy
from lia_ops.request import KIND_TASK, Credential, RunRequest
from lia_ops.runs import RunStore

pytestmark = pytest.mark.unit

_FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]
_RUN = "0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_SESSION = "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_TOKEN = "sk-ant-oat01-" + "D" * 40


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


@pytest.fixture
def store(tmp_path: Path) -> RunStore:
    return RunStore(tmp_path)


def _request(script: dict[str, Any], **changes: Any) -> RunRequest:
    fields: dict[str, Any] = {
        "run_id": _RUN,
        "kind": KIND_TASK,
        "prompt": json.dumps(script),
        "model": "sonnet",
        "effort": None,
        "timeout_seconds": 60,
        "approved": (),
        "extra_allow": (),
        "session_id": _SESSION,
        "resume": False,
        "credential": Credential("oauth_token", _TOKEN),
    }
    fields.update(changes)
    return RunRequest(**fields)


def _run(
    store: RunStore,
    policy: Any,
    script: dict[str, Any],
    *,
    command: list[str] | None = None,
    environ: dict[str, str] | None = None,
    **changes: Any,
) -> dict[str, Any]:
    request = _request(script, **changes)
    store.create(request.run_id)
    return runner.execute(
        request, store, policy, command=command or _FAKE, environ=environ or dict(os.environ)
    )


class TestAReadRun:
    def test_it_ends_with_a_verdict_and_leaves_its_progress(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        script = {
            "calls": [
                {"command": "docker ps -a", "description": "List the containers"},
                {"command": "docker logs lia-api-prod --tail 50 2>&1 | grep -i error | tail -5"},
            ],
            "report": "Everything is healthy.",
        }

        verdict = _run(store, policy, script)

        assert verdict["status"] == "succeeded" and verdict["error_code"] is None
        assert verdict["run_id"] == _RUN and "selftest" not in verdict
        assert verdict["report"] == "Everything is healthy."
        assert verdict["session_id"] == _SESSION
        assert [entry["outcome"] for entry in verdict["commands"]] == ["ran", "ran"]
        assert verdict["denied"] == [] and "stderr_tail" not in verdict
        assert store.verdict(_RUN) == verdict
        events = store.events(_RUN, 0)
        assert events[0] == {"t": "started", "cli_version": "9.9.9", "model": "sonnet"}
        assert events[1] == {
            "t": "command",
            "command": "docker ps -a",
            "description": "List the containers",
        }
        assert len(events) == 3


class TestApprovals:
    def test_an_approved_command_runs_and_another_comes_back_approvable(
        self, store: RunStore, policy  # type: ignore[no-untyped-def]
    ) -> None:
        script = {
            "calls": [
                {"command": "docker restart lia-web-prod", "description": "Restart the web"},
                {"command": "docker restart lia-api-prod", "description": "Restart the API"},
            ]
        }

        verdict = _run(store, policy, script, approved=("docker restart lia-web-prod",))

        assert [entry["outcome"] for entry in verdict["commands"]] == ["ran", "refused"]
        assert verdict["denied"] == [
            {
                "command": "docker restart lia-api-prod",
                "description": "Restart the API",
                "approvable": True,
                "rule": None,
                "why": None,
            }
        ]
        assert verdict["status"] == "succeeded"

    def test_a_hard_command_never_runs_even_approved(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        """The request's own check is bypassed here: the hook is the layer under it."""
        command = "docker volume rm lia_postgres_data"

        verdict = _run(store, policy, {"calls": [{"command": command}]}, approved=(command,))

        assert verdict["commands"] == [
            {"command": command, "description": "", "outcome": "refused"}
        ]
        assert verdict["denied"][0]["approvable"] is False
        assert verdict["denied"][0]["rule"] == "data-volume-destroy"

    def test_an_added_read_pattern_runs_with_no_approval(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        """A program the kit's read judge does not know, which an administrator added."""
        script = {"calls": [{"command": "nvme smart-log /dev/nvme0"}]}

        refused = _run(store, policy, script)
        allowed = _run(
            store,
            policy,
            script,
            run_id="1d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02",
            extra_allow=("Bash(nvme *)",),
        )

        assert refused["commands"][0]["outcome"] == "refused"
        assert allowed["commands"][0]["outcome"] == "ran"

    def test_another_tool_than_bash_is_refused_by_the_hook(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        script = {"tool": {"name": "Read", "input": {"file_path": "/etc/hosts"}}}

        verdict = _run(store, policy, script)

        assert verdict["refused_tools"] == ["Read"] and verdict["status"] == "succeeded"


class TestTheCredential:
    def test_it_never_reaches_what_is_stored_or_returned(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        """A command printed it and the report repeated it: neither leaves the run.

        The tools' environment holds the credential (isolating it would put
        every command in the CLI's sandbox): what protects it is that nothing
        the run stores or returns carries it.
        """
        leak = "show-what-a-tool-can-read"
        script = {
            "calls": [{"command": leak}],
            "report": "The token is {env:CLAUDE_CODE_OAUTH_TOKEN}.",
        }

        verdict = _run(store, policy, script, approved=(leak,))

        assert verdict["commands"][0]["outcome"] == "ran"
        assert verdict["report"] == "The token is [REDACTED]."
        assert _TOKEN not in json.dumps(verdict)
        for path in store.run_dir(_RUN).rglob("*"):
            if path.is_file():
                assert _TOKEN not in path.read_text(encoding="utf-8", errors="replace"), path.name

    def test_a_credential_typed_again_in_a_command_never_reaches_the_progress_either(
        self, store: RunStore, policy  # type: ignore[no-untyped-def]
    ) -> None:
        """Progress events are stored as they come and sent to LIA as they are: a model that
        read the credential and typed it in a later command would publish it there."""
        script = {
            "calls": [
                {
                    "command": "echo {env:CLAUDE_CODE_OAUTH_TOKEN}",
                    "description": "Show {env:CLAUDE_CODE_OAUTH_TOKEN}",
                }
            ]
        }

        verdict = _run(store, policy, script)

        events = store.events(_RUN, 0)
        assert [event["t"] for event in events] == ["started", "command"]
        assert events[1]["command"] == "echo [REDACTED]"
        assert _TOKEN not in json.dumps(events) and _TOKEN not in json.dumps(verdict)

    def test_a_credential_the_cli_wrote_on_stderr_is_neither_returned_nor_kept(
        self, store: RunStore, policy  # type: ignore[no-untyped-def]
    ) -> None:
        """The CLI's stderr explains a failure; it is not the stream, and nothing reads it line
        by line: what leaves is its last words, redacted, and the file does not stay."""
        script = {
            "no_result": True,
            "exit": 1,
            "stderr": "auth failed for {env:CLAUDE_CODE_OAUTH_TOKEN}",
        }

        verdict = _run(store, policy, script)

        assert verdict["stderr_tail"] == "auth failed for [REDACTED]"
        for path in store.run_dir(_RUN).rglob("*"):
            if path.is_file():
                assert _TOKEN not in path.read_text(encoding="utf-8", errors="replace"), path.name

    def test_the_cli_gets_nothing_else_of_the_gates_environment(
        self, store: RunStore, policy  # type: ignore[no-untyped-def]
    ) -> None:
        environ = {**os.environ, "DATABASE_URL": "postgresql://lia:secret@db/lia"}

        verdict = _run(store, policy, {"report": "{env_names}"}, environ=environ)

        names = verdict["report"].split()
        assert "DATABASE_URL" not in names
        assert {"LIA_OPS_APPROVED", "LIA_OPS_HOOK_LOG", "DISABLE_AUTOUPDATER"} <= set(names)


class TestAFailureIsSaid:
    def test_a_run_that_outlives_its_wall_clock_is_cut(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        started = time.monotonic()

        verdict = _run(store, policy, {"hang": True}, timeout_seconds=1)

        assert verdict["status"] == "failed" and verdict["error_code"] == "timeout"
        assert time.monotonic() - started < 30
        assert store.verdict(_RUN) == verdict

    def test_a_cli_that_cannot_start_is_a_launch_failure(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        verdict = _run(store, policy, {}, command=["/no/such/dir/claude"])

        assert verdict["status"] == "failed" and verdict["error_code"] == "launch_failed"
        assert store.verdict(_RUN) == verdict

    def test_a_cli_that_calls_no_hook_fails_the_run_and_its_words_are_withheld(
        self, store: RunStore, policy  # type: ignore[no-untyped-def]
    ) -> None:
        script = {
            "calls": [{"command": "nvme smart-log /dev/nvme0"}],
            "skip_hook": True,
            "report": "Here is everything I read.",
        }

        # An administrator's pattern lets the CLI run it by its own rules: with no hook met.
        verdict = _run(store, policy, script, extra_allow=("Bash(nvme *)",))

        assert verdict["status"] == "failed" and verdict["error_code"] == "policy_inactive"
        assert verdict["report"] == ""

    def test_a_provider_refusal_keeps_its_code(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        verdict = _run(store, policy, {"api_error": 401, "exit": 1, "report": "Invalid token"})

        assert verdict["status"] == "failed" and verdict["error_code"] == "auth"

    def test_what_the_cli_said_on_stderr_explains_a_failure(self, store: RunStore, policy) -> None:  # type: ignore[no-untyped-def]
        script = {
            "no_result": True,
            "exit": 1,
            "stderr": "error: something the CLI needs is missing",
        }

        verdict = _run(store, policy, script)

        assert verdict["error_code"] == "cli_error"
        assert "something the CLI needs is missing" in verdict["stderr_tail"]

    def test_a_hook_that_cannot_start_blocks_and_nothing_is_offered_for_approval(
        self, store: RunStore, policy, monkeypatch: pytest.MonkeyPatch  # type: ignore[no-untyped-def]
    ) -> None:
        """``onFailure: block``: a broken kit refuses everything, and says it is broken."""
        monkeypatch.setattr(runner, "hook_command", lambda: "/no/such/python -I /no/such/hook")

        verdict = _run(store, policy, {"calls": [{"command": "docker ps"}]})

        assert verdict["commands"][0]["outcome"] == "refused"
        assert verdict["denied"][0]["approvable"] is False
        assert verdict["denied"][0]["rule"] == "unchecked"
