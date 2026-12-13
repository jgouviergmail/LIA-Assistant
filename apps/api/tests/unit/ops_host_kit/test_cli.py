"""How the kit starts the CLI: every bound on its command line, nothing private on it.

A command line is world-readable on a host (``ps``): the prompt, the approved
commands and the credential never travel on it. The environment the CLI gets
is built, not inherited: in development the gate runs inside LIA's API
process, whose environment holds every secret of the instance.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from lia_ops import KIT_ROOT, cli
from lia_ops.policy import load_policy
from lia_ops.request import KIND_TASK, Credential, RunRequest

pytestmark = pytest.mark.unit

_TOKEN = "sk-ant-oat01-" + "C" * 40
_SESSION = "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_HOOK = "/usr/bin/python3 -I /opt/lia-ops/bin/lia-ops-hook"
_CONTEXT = Path("/opt/lia-ops/context.md")


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


@pytest.fixture
def request_() -> RunRequest:
    return RunRequest(
        run_id="0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01",
        kind=KIND_TASK,
        prompt="Restart the web container, then check it is healthy.",
        model="sonnet",
        effort="medium",
        timeout_seconds=300,
        approved=("docker restart lia-web-prod",),
        extra_allow=("Bash(sensors *)",),
        session_id=_SESSION,
        resume=False,
        credential=Credential("oauth_token", _TOKEN),
    )


def _option(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


class TestTheCommandLine:
    def test_a_run_states_every_bound_the_kit_enforces(self, policy, request_: RunRequest) -> None:  # type: ignore[no-untyped-def]
        argv = cli.build_argv(["claude"], request_, policy, hook=_HOOK, context=_CONTEXT)

        assert argv[:2] == ["claude", "-p"]
        assert "--restricted" in argv
        assert _option(argv, "--tools") == "Bash"
        assert _option(argv, "--permission-prompts") == "none"
        assert _option(argv, "--output-format") == "stream-json"
        assert "--verbose" in argv
        # R60: reads are the hook's to allow; only an administrator's patterns reach the CLI.
        assert _option(argv, "--allowedTools").split(",") == ["Bash(sensors *)"]
        assert _option(argv, "--disallowedTools").split(",") == list(policy.deny_tools)
        assert _option(argv, "--append-system-prompt-file") == str(_CONTEXT)
        assert (_option(argv, "--model"), _option(argv, "--effort")) == ("sonnet", "medium")

    def test_every_tool_call_meets_a_hook_whose_failure_blocks(
        self, policy, request_: RunRequest  # type: ignore[no-untyped-def]
    ) -> None:
        argv = cli.build_argv(["claude"], request_, policy, hook=_HOOK, context=_CONTEXT)

        settings = json.loads(_option(argv, "--settings"))
        assert settings == {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "*",
                        "hooks": [
                            {
                                "type": "command",
                                "command": _HOOK,
                                "timeout": cli.HOOK_TIMEOUT_SECONDS,
                                "onFailure": "block",
                            }
                        ],
                    }
                ]
            }
        }

    def test_a_new_session_is_named_and_a_resumed_one_is_resumed(
        self, policy, request_: RunRequest  # type: ignore[no-untyped-def]
    ) -> None:
        new = cli.build_argv(["claude"], request_, policy, hook=_HOOK, context=_CONTEXT)
        resumed = cli.build_argv(
            ["claude"], replace(request_, resume=True), policy, hook=_HOOK, context=_CONTEXT
        )

        assert _option(new, "--session-id") == _SESSION and "--resume" not in new
        assert _option(resumed, "--resume") == _SESSION and "--session-id" not in resumed

    def test_no_administrator_pattern_leaves_the_cli_no_allow_rule(
        self, policy, request_: RunRequest  # type: ignore[no-untyped-def]
    ) -> None:
        """What the hook does not allow is refused, and reaches the card as approvable."""
        bare = replace(request_, extra_allow=())

        argv = cli.build_argv(["claude"], bare, policy, hook=_HOOK, context=_CONTEXT)

        assert "--allowedTools" not in argv

    def test_no_effort_leaves_the_clis_own(self, policy, request_: RunRequest) -> None:  # type: ignore[no-untyped-def]
        argv = cli.build_argv(
            ["claude"], replace(request_, effort=None), policy, hook=_HOOK, context=_CONTEXT
        )

        assert "--effort" not in argv

    def test_nothing_private_travels_on_the_command_line(
        self, policy, request_: RunRequest  # type: ignore[no-untyped-def]
    ) -> None:
        """``ps`` shows a command line to every account of the host."""
        argv = cli.build_argv(["claude"], request_, policy, hook=_HOOK, context=_CONTEXT)

        line = " ".join(argv)
        assert _TOKEN not in line
        assert request_.prompt not in line
        assert "docker restart lia-web-prod" not in line


class TestTheEnvironment:
    def test_it_is_built_never_inherited(self, request_: RunRequest) -> None:
        base = {
            "HOME": "/home/ops",
            "PATH": "/usr/bin",
            "LANG": "C.UTF-8",
            "DATABASE_URL": "postgresql://lia:secret@db/lia",
            "FERNET_KEY": "not-for-the-cli",
            "ANTHROPIC_API_KEY": "the-instance-key",
        }

        env = cli.build_env(request_, hook_log=Path("/run/x/hook.jsonl"), base=base)

        assert env["HOME"] == "/home/ops" and env["LANG"] == "C.UTF-8"
        assert "DATABASE_URL" not in env and "FERNET_KEY" not in env
        assert "ANTHROPIC_API_KEY" not in env, "a stray key would be used instead of the token"

    def test_the_credential_reaches_the_variable_its_kind_names(self, request_: RunRequest) -> None:
        token = cli.build_env(request_, hook_log=Path("x"), base={})
        key = cli.build_env(
            replace(request_, credential=Credential("api_key", _TOKEN)),
            hook_log=Path("x"),
            base={},
        )

        assert token["CLAUDE_CODE_OAUTH_TOKEN"] == _TOKEN and "ANTHROPIC_API_KEY" not in token
        assert key["ANTHROPIC_API_KEY"] == _TOKEN and "CLAUDE_CODE_OAUTH_TOKEN" not in key

    def test_the_hook_reads_its_approvals_and_its_log_from_it(self, request_: RunRequest) -> None:
        env = cli.build_env(request_, hook_log=Path("/run/x/hook.jsonl"), base={})

        assert json.loads(env["LIA_OPS_APPROVED"]) == ["docker restart lia-web-prod"]
        assert env["LIA_OPS_HOOK_LOG"] == str(Path("/run/x/hook.jsonl"))

    def test_the_kits_helpers_come_first_on_the_path(self, request_: RunRequest) -> None:
        env = cli.build_env(request_, hook_log=Path("x"), base={"PATH": "/usr/bin"})

        assert env["PATH"].split(os.pathsep) == [str(KIT_ROOT / "bin"), "/usr/bin"]

    def test_a_run_changes_nothing_behind_the_administrators_back(
        self, request_: RunRequest
    ) -> None:
        """No self-update, no memory kept between runs, no command left running."""
        env = cli.build_env(request_, hook_log=Path("x"), base={})

        assert env["DISABLE_AUTOUPDATER"] == "1"
        assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
        assert env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"


class TestFindingTheCli:
    def test_the_accounts_own_install_comes_first(self, tmp_path: Path) -> None:
        own = tmp_path / ".local" / "bin" / "claude"
        own.parent.mkdir(parents=True)
        own.write_text("", encoding="utf-8")

        assert cli.find_cli(home=tmp_path, path=str(tmp_path)) == [str(own)]

    def test_no_cli_is_said(self, tmp_path: Path) -> None:
        assert cli.find_cli(home=tmp_path, path=str(tmp_path)) is None

    def test_the_version_is_what_the_cli_prints(self) -> None:
        command = [sys.executable, "-c", "print('2.1.287 (Claude Code)')"]

        assert cli.cli_version(command, os.environ) == "2.1.287"

    def test_the_cli_is_asked_its_version_without_the_gates_secrets(self) -> None:
        """The stand-in answers a version only when the secret did not reach it."""
        code = "import os; print('leaked' if 'DATABASE_URL' in os.environ else '1.2.3')"
        environ = {**os.environ, "DATABASE_URL": "postgresql://lia:secret@db/lia"}

        assert cli.cli_version([sys.executable, "-c", code], environ) == "1.2.3"

    @pytest.mark.parametrize(
        "command",
        [
            [sys.executable, "-c", "print('no version here')"],
            [sys.executable, "-c", "import sys; sys.exit(3)"],
            ["/no/such/dir/claude"],
        ],
    )
    def test_a_cli_that_does_not_answer_has_no_version(self, command: list[str]) -> None:
        assert cli.cli_version(command, os.environ) is None

    def test_the_hook_runs_isolated_from_the_accounts_python_settings(self) -> None:
        """``-I``: no ``PYTHON*`` variable, no user site, no current directory on the path."""
        command = cli.hook_command("/usr/bin/python3")

        assert command.split()[:2] == ["/usr/bin/python3", "-I"]
        assert command.endswith("lia-ops-hook") or command.endswith("lia-ops-hook'")
