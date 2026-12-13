"""A stand-in for the Claude CLI, for the kit's offline tests.

It replays the contract measured on the real CLI (2026-12-08, CLI 2.1.287) and
stated by its documentation: the prompt arrives on stdin; every tool call
meets the ``PreToolUse`` hook given by ``--settings``; a hook ``deny`` blocks,
a hook ``allow`` runs, and with no answer the rules of ``--allowedTools``
decide, every part of a compound command having to be allowed; a hook that
fails blocks when it declares ``onFailure: block``; a refusal is listed in the
result's ``permission_denials``, and the result says ``success`` either way.

The prompt it is given is its SCRIPT, a JSON object:

- ``calls``: the Bash commands to attempt, each ``{"command", "description"}``;
  the command ``show-what-a-tool-can-read`` « prints » the credential a tool
  finds in its environment, as a command no rule recognises would;
- ``tool``: one call of another tool, ``{"name", "input"}``;
- ``report``: the final words; ``{env:NAME}`` and ``{env_names}`` are filled in;
- ``{env:NAME}`` is filled in a call's words and in ``stderr`` too: a model that
  read a value may type it again anywhere;
- ``hang`` (never ends), ``sleep`` (seconds before the first call),
  ``no_result`` (no result line), ``exit`` (status), ``api_error`` (a provider
  refusal by status), ``skip_hook`` (a CLI that calls no hook), ``stderr``
  (words on stderr).

A prompt that is prose is followed the way a model follows it: each line of
its numbered list is attempted as one command, in order. The argument
``--fake-skip-hook`` makes any run one of a CLI that calls no hook.

It is test tooling: nothing in the kit imports it.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from typing import Any

VERSION = "9.9.9"
_READ_ONLY = {"ls", "cat", "echo", "head", "tail", "grep", "wc", "du", "find", "stat", "which"}
_SEPARATORS = re.compile(r"\|\||&&|[;|&\n]")
_FD_REDIRECT = re.compile(r"\d?>&\d")
_NUMBERED = re.compile(r"^\d+\. (.+)$", re.MULTILINE)
_ENV_SLOT = re.compile(r"\{env:([A-Z_]+)\}")
# Named tuples, never listed in the ``except`` itself: this file is formatted for
# LIA's Python and run by a host's older one, which refuses ``except A, B:``.
_HOOK_DID_NOT_RUN = (OSError, subprocess.SubprocessError)
_HOOK_ANSWER_UNREADABLE = (ValueError, KeyError, TypeError)


def _option(name: str) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def _emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def _hook() -> dict[str, Any] | None:
    settings = json.loads(_option("--settings") or "{}")
    groups = settings.get("hooks", {}).get("PreToolUse", [])
    return groups[0]["hooks"][0] if groups else None


def _ask_hook(hook: dict[str, Any] | None, payload: dict[str, Any]) -> str:
    """The hook's decision: ``allow``, ``deny`` or ``pass``."""
    if hook is None:
        return "pass"
    on_failure = "deny" if hook.get("onFailure") == "block" else "pass"
    try:
        done = subprocess.run(
            shlex.split(hook["command"]),
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=hook.get("timeout", 600),
            check=False,
        )
    except _HOOK_DID_NOT_RUN:
        return on_failure
    if done.returncode == 2:
        return "deny"
    if done.returncode != 0:
        return on_failure
    if not done.stdout.strip():
        return "pass"
    try:
        return str(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"])
    except _HOOK_ANSWER_UNREADABLE:
        return on_failure


def _rule_allows(rule: str, part: str) -> bool:
    inner = rule[5:-1]
    if inner.endswith(" *"):
        return part.startswith(inner[:-1])
    return part == inner


def _natively_allowed(command: str, rules: list[str]) -> bool:
    plain = _FD_REDIRECT.sub("", command)
    parts = [part.strip() for part in _SEPARATORS.split(plain) if part.strip()]
    return bool(parts) and all(
        part.split()[0] in _READ_ONLY or any(_rule_allows(rule, part) for rule in rules)
        for part in parts
    )


def _output_of(command: str) -> str:
    if command == "show-what-a-tool-can-read":
        return " ".join(
            os.environ.get(name, "") for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
        )
    return "ok"


def _tool_use(call_id: str, name: str, tool_input: dict[str, Any], session: str) -> None:
    _emit(
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": call_id, "name": name, "input": tool_input}],
            },
            "session_id": session,
        }
    )


def _tool_result(call_id: str, content: str, is_error: bool, session: str) -> None:
    _emit(
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": content,
                        "is_error": is_error,
                    }
                ],
            },
            "session_id": session,
        }
    )


def _attempt(
    call_id: str,
    name: str,
    tool_input: dict[str, Any],
    session: str,
    script: dict[str, Any],
    denials: list[dict[str, Any]],
) -> None:
    """One tool call: the hook first, then the rules, then the « run »."""
    _tool_use(call_id, name, tool_input, session)
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": name,
        "tool_use_id": call_id,
        "tool_input": tool_input,
        "session_id": session,
    }
    decision = "pass" if script.get("skip_hook") else _ask_hook(_hook(), payload)
    command = str(tool_input.get("command", ""))
    rules = [rule for rule in (_option("--allowedTools") or "").split(",") if rule]
    if decision == "pass" and name == "Bash" and not _natively_allowed(command, rules):
        _emit(
            {
                "type": "system",
                "subtype": "permission_denied",
                "tool_name": name,
                "tool_use_id": call_id,
                "session_id": session,
            }
        )
        decision = "deny"
    if decision == "deny":
        denials.append({"tool_name": name, "tool_use_id": call_id, "tool_input": tool_input})
        _tool_result(call_id, "Permission for this tool use was denied.", True, session)
        return
    _tool_result(call_id, _output_of(command), False, session)


def _script(prompt: str) -> dict[str, Any]:
    """The script a prompt carries; a prompt in prose is followed as its numbered list."""
    try:
        script = json.loads(prompt)
    except ValueError:
        script = {"calls": [{"command": command} for command in _NUMBERED.findall(prompt)]}
    if "--fake-skip-hook" in sys.argv:
        script["skip_hook"] = True
    return dict(script)


def _typed(text: str) -> str:
    """Words in which a model repeats what it read in its environment (``{env:NAME}``)."""
    return _ENV_SLOT.sub(lambda match: os.environ.get(match.group(1), ""), text)


def _report(script: dict[str, Any]) -> str:
    text = _typed(str(script.get("report", "Done.")))
    return text.replace("{env_names}", " ".join(sorted(os.environ)))


def main() -> int:
    if "--version" in sys.argv:
        sys.stdout.write(f"{VERSION} (Claude Code)\n")
        return 0
    if sys.argv[1:2] in (["update"], ["install"]):
        sys.stdout.write("fake " + " ".join(sys.argv[1:]) + "\n")
        return 0
    script = _script(sys.stdin.read())
    session = _option("--session-id") or _option("--resume") or ""
    sys.stdout.write("Claude configuration file not found at: /nonexistent/.claude.json\n")
    if script.get("stderr"):
        sys.stderr.write(_typed(str(script["stderr"])) + "\n")
    _emit(
        {
            "type": "system",
            "subtype": "init",
            "session_id": session,
            "tools": (_option("--tools") or "").split(","),
            "model": _option("--model"),
            "claude_code_version": VERSION,
        }
    )
    if script.get("hang"):
        time.sleep(3600)
    time.sleep(float(script.get("sleep", 0)))
    denials: list[dict[str, Any]] = []
    for index, call in enumerate(script.get("calls", []), start=1):
        typed = {key: _typed(str(value)) for key, value in dict(call).items()}
        _attempt(f"c{index}", "Bash", typed, session, script, denials)
    if script.get("tool"):
        tool = script["tool"]
        _attempt("t1", tool["name"], tool["input"], session, script, denials)
    if script.get("no_result"):
        return int(script.get("exit", 0))
    failed = script.get("api_error") is not None
    _emit(
        {
            "type": "result",
            "subtype": "error_during_execution" if failed else "success",
            "is_error": failed,
            "result": _report(script),
            "session_id": session,
            "num_turns": len(script.get("calls", [])) + 1,
            "total_cost_usd": 0.01,
            "api_error_status": script.get("api_error"),
            "permission_denials": denials,
        }
    )
    return int(script.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
