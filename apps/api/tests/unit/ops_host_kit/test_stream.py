"""The kit reads the CLI's stream: progress for the person, ONE verdict for the record.

Measured on a production instance: the CLI answered ``subtype: success`` to a
run whose command had been refused, a parser read a noisy stdout as a success
whose report was the raw text, and « no output » was a success too. The
runner is the one reader of the stream: a run succeeded when the CLI said so
on a result line it actually wrote, every call that ran met the hook, and
nothing else.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from lia_ops.policy import load_policy
from lia_ops.stream import StreamReader, progress_event, scrub

from tests.unit.ops_host_kit import streams as s

pytestmark = pytest.mark.unit

_TOKEN = "sk-ant-oat01-" + "A" * 40


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


def _verdict(
    lines: list[str],
    policy: Any,
    hooks: list[dict[str, Any]] | None = None,
    **facts: Any,
) -> dict[str, Any]:
    reader = StreamReader()
    for stream_line in lines:
        reader.feed(stream_line)
    settled = {"exit_code": 0, "timed_out": False, "elapsed_ms": 5000}
    return reader.verdict(hook_records=hooks or [], policy=policy, **{**settled, **facts})


class TestAReadRunThatSucceeded:
    def test_the_report_and_the_commands_are_stated(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [
            "Claude configuration file not found at: /home/x/.claude.json",
            s.init(),
            s.bash_call("c1", "docker ps -a", "List containers"),
            *s.hook_events(),
            s.tool_result("c1", "lia-api-prod Up 3 days"),
            s.rate_limit(0.42),
            s.text("All containers are healthy."),
            s.result("All containers are healthy."),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1")])

        assert verdict["status"] == "succeeded" and verdict["error_code"] is None
        assert verdict["report"] == "All containers are healthy."
        assert verdict["session_id"] == s.SESSION
        assert verdict["commands"] == [
            {"command": "docker ps -a", "description": "List containers", "outcome": "ran"}
        ]
        assert verdict["denied"] == []
        assert verdict["cli_version"] == "2.1.287"
        assert verdict["rate_limit"] == {
            "status": "allowed",
            "window": "seven_day",
            "utilization": 0.42,
            "resets_at": 1_796_745_600,
        }
        assert verdict["num_turns"] == 3 and verdict["cost_usd"] == 0.0125
        assert verdict["duration_ms"] == 5000


class TestWhatWasRefused:
    """What the CLI's rules refused may be approved; what the hard list refused may not."""

    def test_each_refusal_says_whether_it_can_be_approved(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [
            s.init(),
            s.bash_call("c1", "docker ps", "List"),
            s.tool_result("c1"),
            s.bash_call("c2", "docker restart lia-web-prod", "Restart the web container"),
            s.permission_denied("c2"),
            s.tool_result("c2", "Permission for this tool use was denied.", is_error=True),
            s.bash_call("c3", "docker volume rm lia_data", "Remove the volume"),
            s.tool_result("c3", "PreToolUse:Bash hook error", is_error=True),
            s.bash_call("c4", "docker restart lia-api-prod", "Restart the API"),
            s.tool_result("c4", "lia-api-prod"),
            s.result(
                "Restarted the API. The web restart needs your approval.",
                denials=[
                    s.denial("c2", "docker restart lia-web-prod", "Restart the web container"),
                    s.denial("c3", "docker volume rm lia_data", "Remove the volume"),
                ],
            ),
        ]
        hooks = [
            s.hook_record("c1"),
            s.hook_record("c2"),
            s.hook_record("c3", "deny", "data-volume-destroy"),
            s.hook_record("c4", "allow"),
        ]

        verdict = _verdict(lines, policy, hooks)

        assert verdict["status"] == "succeeded"
        assert [entry["outcome"] for entry in verdict["commands"]] == [
            "ran",
            "refused",
            "refused",
            "ran",
        ]
        assert verdict["denied"] == [
            {
                "command": "docker restart lia-web-prod",
                "description": "Restart the web container",
                "approvable": True,
                "rule": None,
                "why": None,
            },
            {
                "command": "docker volume rm lia_data",
                "description": "Remove the volume",
                "approvable": False,
                "rule": "data-volume-destroy",
                "why": policy.hard_rule("docker volume rm lia_data").why,
            },
        ]

    @pytest.mark.parametrize(
        ("command", "rule", "advice"),
        [
            (
                "docker restart lia-web-prod\ndocker restart lia-api-prod",
                "not-one-line",
                "one per command",
            ),
            ("docker restart lia-web-prod\t--time 5", "not-one-line", "one per command"),
            ("docker restart " + "x" * 2100, "too-long", "shorter commands"),
        ],
        ids=["two-lines", "a-tab", "too-long"],
    )
    def test_a_refused_command_no_approval_could_carry_says_so_and_what_to_do(
        self, policy, command: str, rule: str, advice: str  # type: ignore[no-untyped-def]
    ) -> None:
        """An approval is one visible line of bounded length: a refused command of another
        shape, offered « approvable », would be proposed, shown, and refused again."""
        lines = [
            s.init(),
            s.bash_call("c1", command, "Restart both"),
            s.permission_denied("c1"),
            s.tool_result("c1", "Permission for this tool use was denied.", is_error=True),
            s.result("Two restarts wait."),
        ]

        (entry,) = _verdict(lines, policy, [s.hook_record("c1")])["denied"]

        assert entry["approvable"] is False and entry["rule"] == rule
        assert advice in entry["why"]

    def test_a_hard_refusal_keeps_its_rule_whatever_the_commands_shape(self, policy) -> None:  # type: ignore[no-untyped-def]
        """Never approvable is said before « write it differently »: no shape lifts a hard rule."""
        command = "docker ps\ndocker volume rm lia_data"
        lines = [
            s.init(),
            s.bash_call("c1", command, "Clean"),
            s.tool_result("c1", "PreToolUse:Bash hook error", is_error=True),
            s.result("Refused."),
        ]

        (entry,) = _verdict(lines, policy, [s.hook_record("c1", "deny", "data-volume-destroy")])[
            "denied"
        ]

        assert entry["approvable"] is False and entry["rule"] == "data-volume-destroy"

    def test_a_hard_refusal_is_known_from_the_hook_alone(self, policy) -> None:  # type: ignore[no-untyped-def]
        """The run was cut before its result line: the hook's line still says « refused »."""
        lines = [
            s.init(),
            s.bash_call("c1", "docker volume rm lia_data"),
            s.tool_result("c1", "blocked", is_error=True),
        ]

        verdict = _verdict(
            lines,
            policy,
            [s.hook_record("c1", "deny", "data-volume-destroy")],
            exit_code=None,
            timed_out=True,
        )

        assert verdict["commands"][0]["outcome"] == "refused"
        assert verdict["denied"][0]["approvable"] is False

    def test_a_command_refused_twice_is_listed_once(self, policy) -> None:  # type: ignore[no-untyped-def]
        """The model retries: the administrator approves a command, not attempts."""
        lines = [
            s.init(),
            s.bash_call("c1", "docker restart lia-web-prod"),
            s.tool_result("c1", "denied", is_error=True),
            s.bash_call("c2", "docker restart lia-web-prod"),
            s.tool_result("c2", "denied", is_error=True),
            s.result(
                denials=[
                    s.denial("c1", "docker restart lia-web-prod"),
                    s.denial("c2", "docker restart lia-web-prod"),
                ]
            ),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1"), s.hook_record("c2")])

        assert [entry["command"] for entry in verdict["denied"]] == ["docker restart lia-web-prod"]

    def test_an_approved_command_the_cli_still_refused_cannot_be_approved_again(
        self, policy  # type: ignore[no-untyped-def]
    ) -> None:
        """Approving it a second time would change nothing: the loop is closed here."""
        lines = [
            s.init(),
            s.bash_call("c1", "docker restart lia-web-prod"),
            s.tool_result("c1", "denied", is_error=True),
            s.result(denials=[s.denial("c1", "docker restart lia-web-prod")]),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1", "allow")])

        assert verdict["denied"] == [
            {
                "command": "docker restart lia-web-prod",
                "description": "",
                "approvable": False,
                "rule": "cli-refused",
                "why": "The CLI refused this command although it was approved.",
            }
        ]

    def test_a_refused_tool_that_is_no_command_is_counted_never_approvable(
        self, policy  # type: ignore[no-untyped-def]
    ) -> None:
        lines = [
            s.init(),
            s.tool_call("r1", "Read", {"file_path": "/etc/hosts"}),
            s.tool_result("r1", "refused", is_error=True),
            s.result(
                denials=[
                    {
                        "tool_name": "Read",
                        "tool_use_id": "r1",
                        "tool_input": {"file_path": "/etc/hosts"},
                    }
                ]
            ),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("r1", "deny", "not-a-command")])

        assert verdict["denied"] == [] and verdict["refused_tools"] == ["Read"]
        assert verdict["commands"] == []

    def test_a_command_that_failed_on_its_own_is_not_a_refusal(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [
            s.init(),
            s.bash_call("c1", "docker logs no-such-container"),
            s.tool_result("c1", "Error: No such container", is_error=True),
            s.result("That container does not exist."),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1")])

        assert verdict["commands"][0]["outcome"] == "failed" and verdict["denied"] == []


class TestAFailureIsSaid:
    """Never guessed, never read as a success (ADR-303)."""

    @pytest.mark.parametrize(
        ("status", "code"),
        [(401, "auth"), (403, "auth"), (429, "rate_limited"), (500, "provider"), (529, "provider")],
    )
    def test_a_provider_refusal_is_classified_by_its_status(
        self, policy, status: int, code: str  # type: ignore[no-untyped-def]
    ) -> None:
        lines = [
            s.init(),
            s.result(
                "API error",
                is_error=True,
                subtype="error_during_execution",
                api_error_status=status,
            ),
        ]

        verdict = _verdict(lines, policy, exit_code=1)

        assert verdict["status"] == "failed" and verdict["error_code"] == code

    def test_an_error_the_cli_declares_is_a_failure(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [s.init(), s.result("ran out of turns", is_error=True, subtype="error_max_turns")]

        verdict = _verdict(lines, policy)

        assert verdict["status"] == "failed" and verdict["error_code"] == "cli_error"
        assert verdict["report"] == "ran out of turns", "what the CLI said stays readable"

    def test_a_success_subtype_with_an_error_flag_is_still_a_failure(self, policy) -> None:  # type: ignore[no-untyped-def]
        verdict = _verdict([s.init(), s.result("x", is_error=True)], policy)

        assert verdict["status"] == "failed" and verdict["error_code"] == "cli_error"

    @pytest.mark.parametrize(
        "lines", [[], ["not json at all"], [s.init()], [s.init(), s.text("partial")]]
    )
    def test_no_result_line_is_never_a_success(self, policy, lines: list[str]) -> None:  # type: ignore[no-untyped-def]
        verdict = _verdict(lines, policy, exit_code=1)

        assert verdict["status"] == "failed" and verdict["error_code"] == "cli_error"
        assert verdict["report"] == ""

    def test_a_wall_clock_cut_is_a_timeout_whatever_the_stream_holds(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [s.init(), s.bash_call("c1", "docker logs -f lia-api-prod")]

        verdict = _verdict(lines, policy, [s.hook_record("c1")], exit_code=None, timed_out=True)

        assert verdict["status"] == "failed" and verdict["error_code"] == "timeout"
        assert verdict["commands"][0]["outcome"] == "never"

    def test_a_cli_that_exits_non_zero_after_a_result_is_a_failure(self, policy) -> None:  # type: ignore[no-untyped-def]
        verdict = _verdict([s.init(), s.result()], policy, exit_code=3)

        assert verdict["status"] == "failed" and verdict["error_code"] == "cli_error"


class TestThePolicyWasActuallyEnforced:
    """A run whose calls did not all meet the hook is not trusted, and its words are not shown."""

    def test_a_command_that_ran_without_meeting_the_hook_fails_the_run(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [
            s.init(),
            s.bash_call("c1", "docker ps"),
            s.tool_result("c1"),
            s.bash_call("c2", "docker restart lia-web-prod"),
            s.tool_result("c2", "lia-web-prod"),
            s.result("Everything was restarted."),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1")])

        assert verdict["status"] == "failed" and verdict["error_code"] == "policy_inactive"
        assert verdict["report"] == "", "what an unguarded run read is not passed on"

    def test_another_tool_that_ran_without_meeting_the_hook_fails_the_run_too(
        self, policy  # type: ignore[no-untyped-def]
    ) -> None:
        lines = [
            s.init(),
            s.tool_call("r1", "Read", {"file_path": "/etc/hosts"}),
            s.tool_result("r1", "127.0.0.1 localhost"),
            s.result(),
        ]

        verdict = _verdict(lines, policy)

        assert verdict["error_code"] == "policy_inactive"

    def test_a_call_cut_before_it_ran_owes_no_hook_line(self, policy) -> None:  # type: ignore[no-untyped-def]
        lines = [
            s.init(),
            s.bash_call("c1", "docker ps"),
            s.tool_result("c1"),
            s.bash_call("c2", "df"),
        ]

        verdict = _verdict(lines, policy, [s.hook_record("c1")], exit_code=None, timed_out=True)

        assert verdict["error_code"] == "timeout"

    def test_a_refused_command_the_hook_never_met_cannot_be_approved(
        self, policy  # type: ignore[no-untyped-def]
    ) -> None:
        """Approvable means « the kit checked it against the hard list »: unchecked, it is not.

        Measured: the hook is called before the CLI's own rules, for every
        call. A refusal with no hook line is a hook that did not answer.
        """
        lines = [
            s.init(),
            s.bash_call("c1", "docker restart lia-web-prod"),
            s.tool_result("c1", "denied", is_error=True),
            s.result(denials=[s.denial("c1", "docker restart lia-web-prod")]),
        ]

        verdict = _verdict(lines, policy)

        assert verdict["status"] == "succeeded", "nothing ran unguarded"
        assert verdict["denied"][0]["approvable"] is False
        assert verdict["denied"][0]["rule"] == "unchecked"


class TestProgress:
    """One compact event per thing the person can follow; nothing for the rest."""

    def test_a_command_is_shown_with_what_it_is_for(self) -> None:
        event = progress_event(s.bash_call("c1", "docker ps -a", "List containers"))

        assert event == {
            "t": "command",
            "command": "docker ps -a",
            "description": "List containers",
        }

    def test_another_tool_is_named_with_its_target(self) -> None:
        event = progress_event(s.tool_call("r1", "Grep", {"pattern": "ERROR", "path": "/var/log"}))

        assert event == {"t": "tool", "name": "Grep", "target": "ERROR"}

    def test_the_start_names_the_cli(self) -> None:
        assert progress_event(s.init("2.1.300", "claude-test-2")) == {
            "t": "started",
            "cli_version": "2.1.300",
            "model": "claude-test-2",
        }

    def test_words_on_the_way_are_a_note(self) -> None:
        assert progress_event(s.text("Checking the web container now.")) == {
            "t": "note",
            "text": "Checking the web container now.",
        }

    def test_a_long_command_is_cut_at_a_stated_length(self) -> None:
        event = progress_event(s.bash_call("c1", "echo " + "x" * 5000))

        assert event is not None and len(event["command"]) == 2000

    @pytest.mark.parametrize(
        "quiet",
        [
            "not json",
            "",
            s.tool_result("c1", "output"),
            s.result(),
            s.rate_limit(),
            s.permission_denied("c1"),
            *s.hook_events(),
            json.dumps({"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 50}),
            json.dumps([1, 2]),
            json.dumps({"type": "assistant", "message": "not an object"}),
        ],
    )
    def test_everything_else_is_silent(self, quiet: str) -> None:
        assert progress_event(quiet) is None


class TestACredentialNeverReachesWhatIsStored:
    def test_a_literal_credential_is_replaced(self) -> None:
        text = f'{{"stdout": "CLAUDE_CODE_OAUTH_TOKEN={_TOKEN}"}}'

        assert scrub(text, [_TOKEN]) == '{"stdout": "CLAUDE_CODE_OAUTH_TOKEN=[REDACTED]"}'

    def test_nothing_to_hide_changes_nothing(self) -> None:
        assert scrub("docker ps", []) == "docker ps"
        assert scrub("docker ps", ["", "   "]) == "docker ps"

    def test_a_value_too_short_to_be_a_secret_is_never_used_as_one(self) -> None:
        """A blank or tiny value would redact half the output."""
        assert scrub("exit code 0 for container 0", ["0"]) == "exit code 0 for container 0"
