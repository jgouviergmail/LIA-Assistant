"""The kit's ``PreToolUse`` hook: the one place a command is approved or refused for good.

Measured on the CLI (2026-12-08): a hook answering ``allow`` runs a command no
allow rule matches, compared as the exact string; a hook answering ``deny``
blocks a command an allow rule matches; with no answer, the CLI's own rules
decide. So the hook answers what the kit owns — the hard list, the
administrator's approvals and, since the owner's rule of 2026-12-09, the reads
its own judge proves (R60) — and stays silent on the rest, which reaches a card.

The CLI lets a call through when its hook fails (an exit code other than 0 or
2 is a non-blocking error): the hook fails CLOSED here, by answering ``deny``
whatever went wrong.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from lia_ops import hook
from lia_ops.policy import load_policy

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


def _call(command: str, tool: str = "Bash", tool_use_id: str = "toolu_1") -> str:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_use_id": tool_use_id,
            "tool_input": {"command": command, "description": "probe"},
        }
    )


def _decision(output: str) -> dict[str, str]:
    return json.loads(output)["hookSpecificOutput"]  # type: ignore[no-any-return]


class _Stdin:
    def __init__(self, text: str) -> None:
        self._text = text

    def read(self) -> str:
        return self._text


class TestTheDecision:
    """Hard first, then the exact approval, then a proven read, then nothing."""

    def test_a_hard_command_is_denied_with_its_reason(self, policy) -> None:  # type: ignore[no-untyped-def]
        output, record = hook.answer(_call("docker volume rm lia_postgres_data"), {}, policy)

        decision = _decision(output)
        assert decision["hookEventName"] == "PreToolUse"
        assert decision["permissionDecision"] == "deny"
        assert "data" in decision["permissionDecisionReason"].lower()
        assert record == {
            "tool_use_id": "toolu_1",
            "decision": "deny",
            "rule": "data-volume-destroy",
        }

    def test_an_approved_command_is_allowed_as_the_exact_string(self, policy) -> None:  # type: ignore[no-untyped-def]
        environ = {hook.ENV_APPROVED: json.dumps(["docker restart lia-web-prod"])}

        output, record = hook.answer(_call("docker restart lia-web-prod"), environ, policy)

        assert _decision(output)["permissionDecision"] == "allow"
        assert record["decision"] == "allow" and record["rule"] is None
        assert record["basis"] == "approved"

    def test_surrounding_blanks_do_not_make_another_command(self, policy) -> None:  # type: ignore[no-untyped-def]
        environ = {hook.ENV_APPROVED: json.dumps(["docker restart lia-web-prod"])}

        output, _ = hook.answer(_call("  docker restart lia-web-prod\n"), environ, policy)

        assert _decision(output)["permissionDecision"] == "allow"

    @pytest.mark.parametrize(
        "typed",
        [
            "docker restart lia-web-prod lia-api-prod",
            "docker restart  lia-web-prod",
            "docker restart lia-web-prod; docker stop lia-api-prod",
            "docker restart lia-api-prod",
        ],
    )
    def test_anything_else_than_the_approved_string_is_not_approved(
        self, policy, typed: str  # type: ignore[no-untyped-def]
    ) -> None:
        """The approval is a string, never a family: the CLI's own rules decide the rest."""
        environ = {hook.ENV_APPROVED: json.dumps(["docker restart lia-web-prod"])}

        output, record = hook.answer(_call(typed), environ, policy)

        assert output == "" and record["decision"] == "pass"

    def test_an_approval_never_lifts_a_hard_rule(self, policy) -> None:  # type: ignore[no-untyped-def]
        """Approved by mistake, or by a compromised API: still refused."""
        command = "docker system prune -a"
        environ = {hook.ENV_APPROVED: json.dumps([command])}

        output, record = hook.answer(_call(command), environ, policy)

        assert _decision(output)["permissionDecision"] == "deny"
        assert record["rule"] == "data-volume-destroy"

    def test_a_read_is_allowed_by_the_kit_itself(self, policy) -> None:  # type: ignore[no-untyped-def]
        """R60: the kit's judge, not the CLI's prefix rules, decides what is a read."""
        output, record = hook.answer(_call("docker ps -a"), {}, policy)

        assert _decision(output)["permissionDecision"] == "allow"
        assert record == {
            "tool_use_id": "toolu_1",
            "decision": "allow",
            "rule": None,
            "basis": "read",
        }

    @pytest.mark.parametrize(
        "command",
        [
            "cat /srv/lia/.env",
            "docker exec lia-api-prod printenv",
            "docker inspect lia-api-prod",
            "docker exec lia-postgres-dev psql -U lia_ops_reader -d lia -c 'SELECT 1'",
        ],
    )
    def test_reads_and_credentials_run_with_no_card(self, policy, command: str) -> None:  # type: ignore[no-untyped-def]
        """Owner rule (2026-12-09): reads and credentials are free."""
        output, _ = hook.answer(_call(command), {}, policy)

        assert _decision(output)["permissionDecision"] == "allow"

    @pytest.mark.parametrize(
        "command",
        [
            "docker logs lia-api-prod 2>&1 | grep 'DROP TABLE'",
            "grep -rn 'rm -rf' /srv/lia/scripts",
            "docker exec lia-postgres-dev psql -U lia_ops_reader -c 'DELETE FROM users'",
        ],
    )
    def test_a_quoted_word_of_a_read_is_no_act(self, policy, command: str) -> None:  # type: ignore[no-untyped-def]
        """R61: on a proven read the hard list reads the skeleton. The reader role's
        DELETE is refused by the server: the role holds no write."""
        output, _ = hook.answer(_call(command), {}, policy)

        assert _decision(output)["permissionDecision"] == "allow"

    def test_the_kit_is_read_never_changed(self, policy) -> None:  # type: ignore[no-untyped-def]
        """R62: `self-tamper` judges what is not a read."""
        read, _ = hook.answer(_call("cat /opt/lia-ops/policy.json"), {}, policy)
        changed, record = hook.answer(_call("cp /tmp/p.json /opt/lia-ops/policy.json"), {}, policy)

        assert _decision(read)["permissionDecision"] == "allow"
        assert _decision(changed)["permissionDecision"] == "deny"
        assert record["rule"] == "self-tamper"

    @pytest.mark.parametrize(
        ("command", "rule"),
        [
            ("rm /tmp/old-report.log", "filesystem-destroy"),
            ("docker exec lia-api-prod rm /app/x", "filesystem-destroy"),
            ("git -C /srv/lia reset --hard", "work-discard"),
            ("apt-get purge nginx", "package-removal"),
        ],
    )
    def test_destruction_never_runs(self, policy, command: str, rule: str) -> None:  # type: ignore[no-untyped-def]
        """The owner's red line: no removal, approved or not."""
        environ = {hook.ENV_APPROVED: json.dumps([command])}

        output, record = hook.answer(_call(command), environ, policy)

        assert _decision(output)["permissionDecision"] == "deny"
        assert record["rule"] == rule

    @pytest.mark.parametrize(
        "command",
        [
            "docker restart lia-web-prod",
            "systemctl restart docker",
            "docker exec lia-postgres-dev psql -U lia -c 'INSERT INTO t VALUES (1)'",
            "echo 'x' >> /etc/motd",
        ],
    )
    def test_an_act_that_destroys_nothing_waits_for_its_card(self, policy, command: str) -> None:  # type: ignore[no-untyped-def]
        output, record = hook.answer(_call(command), {}, policy)

        assert output == "" and record["decision"] == "pass"

    @pytest.mark.parametrize("tool", ["Read", "Write", "WebFetch", "mcp__x__y"])
    def test_a_tool_that_is_no_command_is_refused(self, policy, tool: str) -> None:  # type: ignore[no-untyped-def]
        """A run is offered Bash alone: the kit judges commands, and nothing else runs."""
        output, record = hook.answer(_call("ignored", tool=tool), {}, policy)

        assert _decision(output)["permissionDecision"] == "deny"
        assert record["rule"] == hook.RULE_NOT_A_COMMAND


class TestItFailsClosed:
    """Whatever goes wrong, the answer is a refusal."""

    @pytest.mark.parametrize(
        "stdin",
        ["", "not json", "[]", '{"tool_name": "Bash"}', '{"tool_name": "Bash", "tool_input": []}'],
    )
    def test_an_unreadable_call_is_denied(self, policy, stdin: str) -> None:  # type: ignore[no-untyped-def]
        output, record = hook.answer(stdin, {}, policy)

        assert _decision(output)["permissionDecision"] == "deny"
        assert record["decision"] == "deny" and record["rule"] == hook.RULE_UNREADABLE

    @pytest.mark.parametrize("approved", ["not json", '{"a": 1}', '"docker restart lia-web-prod"'])
    def test_unreadable_approvals_approve_nothing(self, policy, approved: str) -> None:  # type: ignore[no-untyped-def]
        environ = {hook.ENV_APPROVED: approved}

        output, record = hook.answer(_call("docker restart lia-web-prod"), environ, policy)

        assert output == "" and record["decision"] == "pass"

    def test_a_policy_that_cannot_be_read_denies_everything(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(hook, "POLICY_PATH", tmp_path / "missing.json")
        monkeypatch.setattr("sys.stdin", _Stdin(_call("docker ps")))

        assert hook.main() == 0

        assert _decision(capsys.readouterr().out)["permissionDecision"] == "deny"

    def test_a_failure_nobody_foresaw_is_a_refusal_too(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An exception would exit 1, which the CLI reads as « let the call through »."""

        def _broken(*_: object) -> None:
            raise RuntimeError("unforeseen")

        monkeypatch.setattr(hook, "answer", _broken)
        monkeypatch.setattr("sys.stdin", _Stdin(_call("docker ps")))

        assert hook.main() == 0

        assert _decision(capsys.readouterr().out)["permissionDecision"] == "deny"


class TestWhatTheRunnerReadsBack:
    """One line per call: the runner proves the hook met every call that ran."""

    def test_each_call_is_logged_without_the_command(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        log = tmp_path / "hook.jsonl"
        monkeypatch.setenv(hook.ENV_LOG, str(log))
        monkeypatch.delenv(hook.ENV_APPROVED, raising=False)
        monkeypatch.setattr(
            "sys.stdin", _Stdin(_call("docker restart lia-web-prod", tool_use_id="toolu_9"))
        )

        assert hook.main() == 0

        assert capsys.readouterr().out == ""
        lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        assert lines == [{"tool_use_id": "toolu_9", "decision": "pass", "rule": None}]
        assert "docker restart" not in log.read_text(encoding="utf-8")

    def test_a_log_that_cannot_be_written_still_decides(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv(hook.ENV_LOG, str(tmp_path / "no" / "such" / "dir" / "hook.jsonl"))
        monkeypatch.setattr("sys.stdin", _Stdin(_call("docker volume prune")))

        assert hook.main() == 0

        assert _decision(capsys.readouterr().out)["permissionDecision"] == "deny"
