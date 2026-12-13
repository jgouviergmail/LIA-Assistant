"""How the kit starts the Claude CLI: where it is, its command line, its environment.

Every bound the kit enforces is stated on the command line — the one tool, the
read rules, the deny rules, the hook, « nobody answers a permission prompt » —
and nothing private travels on it: a command line is world-readable on a host,
so the prompt goes to stdin, the approved commands and the credential to the
environment.

That environment is BUILT, never inherited. On a host the gate starts from
sshd's; in development it starts inside LIA's API process, whose environment
holds every secret of the instance.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from lia_ops import KIT_ROOT
from lia_ops.hook import ENV_APPROVED, ENV_LOG
from lia_ops.policy import Policy
from lia_ops.request import RunRequest

#: The context the CLI is given on every run.
CONTEXT_PATH = KIT_ROOT / "context.md"
#: Where the hook and the kit's helpers live.
BIN_DIR = KIT_ROOT / "bin"

#: A hook that has not answered by then has failed, and its failure blocks.
HOOK_TIMEOUT_SECONDS = 15
_VERSION_TIMEOUT_SECONDS = 20
_VERSION = re.compile(r"\b(\d+\.\d+\.\d+)\b")

#: The one tool a run is offered: the kit judges commands, and nothing else.
_TOOLS = "Bash"

#: What crosses from the gate's environment to the CLI's, by name.
_PASSTHROUGH = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "SHELL", "TMPDIR")
_DEFAULT_PATH = "/usr/local/bin:/usr/bin:/bin"

#: What a run must not do behind the administrator's back: update the CLI,
#: keep a memory from one run to the next, leave a command running after it.
_FIXED_ENV = {
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
}


def find_cli(home: Path | None = None, path: str | None = None) -> list[str] | None:
    """Where the CLI is: the account's own install first, then the search path.

    Args:
        home: The account's home; the current one by default.
        path: The search path; the process's by default.

    Returns:
        The command that starts the CLI, or None when there is none.
    """
    own = (home or Path.home()) / ".local" / "bin" / "claude"
    if own.is_file():
        return [str(own)]
    found = shutil.which("claude", path=path)
    return [found] if found else None


def base_env(base: Mapping[str, str]) -> dict[str, str]:
    """What any process the kit starts inherits: named variables, the kit's helpers first.

    Args:
        base: The gate's environment.

    Returns:
        The environment, with nothing of the gate's that is not named here.
    """
    env = {name: base[name] for name in _PASSTHROUGH if base.get(name)}
    env["PATH"] = os.pathsep.join([str(BIN_DIR), base.get("PATH") or _DEFAULT_PATH])
    return env


def cli_version(command: Sequence[str], environ: Mapping[str, str]) -> str | None:
    """The version the CLI states, or None when it does not answer.

    Args:
        command: The command that starts the CLI.
        environ: The gate's environment (named variables only cross).

    Returns:
        ``MAJOR.MINOR.PATCH`` as printed by ``--version``.
    """
    try:
        done = subprocess.run(
            [*command, "--version"],
            capture_output=True,
            text=True,
            timeout=_VERSION_TIMEOUT_SECONDS,
            check=False,
            env=base_env(environ),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _VERSION.search(done.stdout) if done.returncode == 0 else None
    return match.group(1) if match else None


def hook_command(python: str = sys.executable) -> str:
    """The shell command the CLI runs before every tool call.

    Args:
        python: The interpreter; the gate's own by default.

    Returns:
        The command, quoted for a POSIX shell. ``-I`` isolates the hook from
        the account's ``PYTHON*`` variables, its user site and the current
        directory.
    """
    return shlex.join([python, "-I", str(BIN_DIR / "lia-ops-hook")])


def build_argv(
    command: Sequence[str],
    request: RunRequest,
    policy: Policy,
    *,
    hook: str,
    context: Path = CONTEXT_PATH,
) -> list[str]:
    """The CLI's command line for one run. The prompt is NOT on it: it goes to stdin.

    Args:
        command: The command that starts the CLI.
        request: The run.
        policy: The kit's policy.
        hook: The hook's shell command.
        context: The context file appended to the CLI's system prompt.

    Returns:
        The argument vector.
    """
    settings = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": hook,
                            "timeout": HOOK_TIMEOUT_SECONDS,
                            "onFailure": "block",
                        }
                    ],
                }
            ]
        }
    }
    argv = [
        *command,
        "-p",
        "--model",
        request.model,
        "--output-format",
        "stream-json",
        "--verbose",
        "--restricted",
        "--tools",
        _TOOLS,
        "--disallowedTools",
        ",".join(policy.deny_tools),
        "--permission-prompts",
        "none",
        "--settings",
        json.dumps(settings),
        "--append-system-prompt-file",
        str(context),
        "--resume" if request.resume else "--session-id",
        request.session_id,
    ]
    # Reads are the hook's to allow (R60): only an administrator's added patterns reach
    # the CLI's own rules. With none, whatever the hook leaves unanswered is refused.
    if request.extra_allow:
        argv += ["--allowedTools", ",".join(request.extra_allow)]
    if request.effort:
        argv += ["--effort", request.effort]
    return argv


def build_env(request: RunRequest, *, hook_log: Path, base: Mapping[str, str]) -> dict[str, str]:
    """The CLI's environment for one run: named variables only.

    Args:
        request: The run.
        hook_log: Where the hook keeps one line per call.
        base: The gate's environment.

    Returns:
        The environment.
    """
    env = base_env(base)
    env.update(_FIXED_ENV)
    env[ENV_APPROVED] = json.dumps(list(request.approved))
    env[ENV_LOG] = str(hook_log)
    env[request.credential.env_name] = request.credential.value
    return env
