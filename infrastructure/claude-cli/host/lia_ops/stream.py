"""Reading the CLI's ``stream-json`` output: progress for the person, ONE verdict.

The kit is the only reader of the CLI's stream format; LIA's API reads the
kit's events and its verdict, whose shape is the protocol's. A CLI release that
changes its stream is absorbed here, and proven by the kit's tests and its
self-test — never by the API guessing.

A run SUCCEEDED when the CLI wrote a result line saying so, exited cleanly,
within its wall clock, and every call that ran met the hook. Anything else is
a failure with a code. A refused command is not one: the CLI answers
« success » to a run whose command was refused, and the refusal is a fact of
the verdict, listed for the administrator to approve — or not, when the hard
list refused it.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from lia_ops.policy import Policy

REDACTED = "[REDACTED]"

#: The error codes of a failed run, the gravest first.
ERROR_POLICY_INACTIVE = "policy_inactive"
ERROR_TIMEOUT = "timeout"
ERROR_CLI = "cli_error"
ERROR_AUTH = "auth"
ERROR_RATE_LIMITED = "rate_limited"
ERROR_PROVIDER = "provider"

#: The rule named for a command the CLI refused although the hook allowed it.
RULE_CLI_REFUSED = "cli-refused"
_WHY_CLI_REFUSED = "The CLI refused this command although it was approved."
#: The rule named for a refused command the hook left no line for. The hook is
#: called before the CLI's own rules, for every call: no line is a hook that did
#: not answer, and a command the kit never checked is not offered for approval.
RULE_UNCHECKED = "unchecked"
_WHY_UNCHECKED = "The kit's check did not answer for this command."

#: Shorter than this, a value is no credential: redacting it would eat the output.
SECRET_MIN_CHARS = 16
#: The longest command an approval carries (the request's own bound reads it):
#: a refused command is kept whole up to there, and one approval can match it.
COMMAND_MAX_CHARS = 2000

#: The rules named for a refused command no approval could carry AS TYPED: an
#: approval is one line of visible characters, of bounded length. Offered as
#: approvable, such a command would be proposed, shown, and refused again.
RULE_NOT_ONE_LINE = "not-one-line"
RULE_TOO_LONG = "too-long"
_WHY_SHAPE = {
    RULE_NOT_ONE_LINE: (
        "An approval is one line of visible characters. Propose this again as its "
        "commands, one per command, each on a single line."
    ),
    RULE_TOO_LONG: (
        f"An approval holds at most {COMMAND_MAX_CHARS} characters. Propose this again "
        "as shorter commands."
    ),
}
_DESCRIPTION_MAX_CHARS = 300
_NOTE_MAX_CHARS = 300
_TARGET_MAX_CHARS = 200
#: The input field that names what a non-Bash tool looks at, first match wins.
_TARGET_FIELDS = ("pattern", "file_path", "path", "query")

_BASH = "Bash"


def scrub(text: str, secrets: Sequence[str]) -> str:
    """Replace every literal occurrence of a credential.

    Args:
        text: A line about to be stored.
        secrets: The credentials the run was given.

    Returns:
        The line, each credential replaced by ``[REDACTED]``.
    """
    for secret in secrets:
        value = secret.strip()
        if len(value) >= SECRET_MIN_CHARS:
            text = text.replace(value, REDACTED)
    return text


def _event(line: str) -> dict[str, Any] | None:
    try:
        event = json.loads(line)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


def _blocks(event: dict[str, Any]) -> list[dict[str, Any]]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _input_of(block: dict[str, Any]) -> dict[str, Any]:
    tool_input = block.get("input")
    return tool_input if isinstance(tool_input, dict) else {}


def _shape_rule(command: object) -> str:
    """Why no approval could carry a command as it was typed; empty when one could."""
    typed = command.strip() if isinstance(command, str) else ""
    if not typed.isprintable():
        return RULE_NOT_ONE_LINE
    return RULE_TOO_LONG if len(typed) > COMMAND_MAX_CHARS else ""


def _tool_progress(block: dict[str, Any]) -> dict[str, Any]:
    tool_input = _input_of(block)
    if block.get("name") == _BASH:
        return {
            "t": "command",
            "command": _text(tool_input.get("command"), COMMAND_MAX_CHARS),
            "description": _text(tool_input.get("description"), _DESCRIPTION_MAX_CHARS),
        }
    target = next((tool_input[name] for name in _TARGET_FIELDS if tool_input.get(name)), "")
    return {
        "t": "tool",
        "name": str(block.get("name") or ""),
        "target": _text(target, _TARGET_MAX_CHARS),
    }


def progress_event(line: str) -> dict[str, Any] | None:
    """What one stream line gives the person to follow, or None.

    Args:
        line: One line of the CLI's stdout.

    Returns:
        ``started``, ``command``, ``tool`` or ``note``; None for a line that is
        not an event, or that says nothing a person follows. How a call ended
        is the verdict's to say: the stream alone cannot tell a refusal from a
        failure while the run is going.
    """
    event = _event(line)
    if event is None:
        return None
    if event.get("type") == "system" and event.get("subtype") == "init":
        return {
            "t": "started",
            "cli_version": event.get("claude_code_version"),
            "model": event.get("model"),
        }
    if event.get("type") != "assistant":
        return None
    blocks = _blocks(event)
    for block in blocks:
        if block.get("type") == "tool_use":
            return _tool_progress(block)
    for block in blocks:
        note = _text(block.get("text"), _NOTE_MAX_CHARS) if block.get("type") == "text" else ""
        if note:
            return {"t": "note", "text": note}
    return None


def _error_code(result: dict[str, Any]) -> str:
    status = result.get("api_error_status")
    if status in (401, 403):
        return ERROR_AUTH
    if status == 429:
        return ERROR_RATE_LIMITED
    if isinstance(status, int) and status >= 500:
        return ERROR_PROVIDER
    return ERROR_CLI


class StreamReader:
    """Accumulates one run's stream, then states its verdict."""

    def __init__(self) -> None:
        self._calls: list[dict[str, str]] = []
        self._results: dict[str, bool] = {}
        self._refused: set[str] = set()
        self._result: dict[str, Any] | None = None
        self._rate_limit: dict[str, Any] | None = None
        self._cli_version: str | None = None
        self._model: str | None = None

    def feed(self, line: str) -> None:
        """Take one line of the stream; a line that is no event is ignored."""
        event = _event(line)
        if event is None:
            return
        kind, subtype = event.get("type"), event.get("subtype")
        if kind == "system" and subtype == "init":
            self._cli_version = event.get("claude_code_version")
            self._model = event.get("model")
        elif kind == "system" and subtype == "permission_denied":
            self._refused.add(str(event.get("tool_use_id")))
        elif kind == "assistant":
            self._take_calls(event)
        elif kind == "user":
            self._take_results(event)
        elif kind == "rate_limit_event":
            self._take_rate_limit(event)
        elif kind == "result":
            self._result = event

    def _take_calls(self, event: dict[str, Any]) -> None:
        for block in _blocks(event):
            if block.get("type") != "tool_use":
                continue
            tool_input = _input_of(block)
            self._calls.append(
                {
                    "id": str(block.get("id")),
                    "name": str(block.get("name") or ""),
                    "command": _text(tool_input.get("command"), COMMAND_MAX_CHARS),
                    "description": _text(tool_input.get("description"), _DESCRIPTION_MAX_CHARS),
                    "shape": _shape_rule(tool_input.get("command")),
                }
            )

    def _take_results(self, event: dict[str, Any]) -> None:
        for block in _blocks(event):
            if block.get("type") == "tool_result":
                self._results[str(block.get("tool_use_id"))] = bool(block.get("is_error"))

    def _take_rate_limit(self, event: dict[str, Any]) -> None:
        info = event.get("rate_limit_info")
        if isinstance(info, dict):
            self._rate_limit = {
                "status": info.get("status"),
                "window": info.get("rateLimitType"),
                "utilization": info.get("utilization"),
                "resets_at": info.get("resetsAt"),
            }

    def _settle_refusals(self, hooks: dict[str, dict[str, Any]]) -> None:
        """A call is refused when the stream, the result line or the hook says so."""
        denials = (self._result or {}).get("permission_denials")
        for entry in denials if isinstance(denials, list) else []:
            if isinstance(entry, dict):
                self._refused.add(str(entry.get("tool_use_id")))
        self._refused.update(
            call_id for call_id, record in hooks.items() if record.get("decision") == "deny"
        )

    def _outcome(self, call_id: str) -> str:
        if call_id in self._refused:
            return "refused"
        if call_id not in self._results:
            return "never"
        return "failed" if self._results[call_id] else "ran"

    def _ran_unguarded(self, hooks: dict[str, dict[str, Any]]) -> bool:
        """Whether a call produced a result without having met the hook."""
        return any(
            call["id"] in self._results
            and call["id"] not in self._refused
            and call["id"] not in hooks
            for call in self._calls
        )

    def _denied(
        self, hooks: dict[str, dict[str, Any]], policy: Policy
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """The refused commands, each once, and the other refused tools."""
        whys = {rule.id: rule.why for rule in policy.hard}
        commands: dict[str, dict[str, Any]] = {}
        tools: list[str] = []
        for call in self._calls:
            if call["id"] not in self._refused:
                continue
            if call["name"] != _BASH:
                if call["name"] not in tools:
                    tools.append(call["name"])
                continue
            record = hooks.get(call["id"]) or {}
            rule: str | None = RULE_UNCHECKED
            why: str | None = _WHY_UNCHECKED
            if record.get("decision") == "pass":
                # The CLI's own rules refused it: the administrator may approve it,
                # unless no approval could carry it as it was typed.
                rule = call["shape"] or None
                why = _WHY_SHAPE.get(call["shape"])
            elif record.get("decision") == "deny":
                rule = str(record.get("rule"))
                why = whys.get(rule)
            elif record.get("decision") == "allow":
                rule, why = RULE_CLI_REFUSED, _WHY_CLI_REFUSED
            commands.setdefault(
                call["command"],
                {
                    "command": call["command"],
                    "description": call["description"],
                    "approvable": rule is None,
                    "rule": rule,
                    "why": why,
                },
            )
        return list(commands.values()), tools

    def _error(self, unguarded: bool, timed_out: bool, exit_code: int | None) -> str | None:
        """Why the run failed, the gravest reason first; None for a success."""
        if unguarded:
            return ERROR_POLICY_INACTIVE
        if timed_out:
            return ERROR_TIMEOUT
        if self._result is None:
            return ERROR_CLI
        if self._result.get("is_error") or self._result.get("subtype") != "success":
            return _error_code(self._result)
        if exit_code != 0:
            return ERROR_CLI
        return None

    def verdict(
        self,
        *,
        hook_records: Sequence[dict[str, Any]],
        policy: Policy,
        exit_code: int | None,
        timed_out: bool,
        elapsed_ms: int,
    ) -> dict[str, Any]:
        """State what the run did.

        Args:
            hook_records: The lines the hook logged, one per call it met.
            policy: The kit's policy (the reason of each hard rule).
            exit_code: The CLI's exit status; None when it was killed.
            timed_out: Whether the runner cut the run at its wall clock.
            elapsed_ms: The run's wall-clock duration.

        Returns:
            The verdict, in the protocol's shape. The report of a run whose
            policy was not enforced is withheld: what it read is not passed on.
        """
        hooks = {str(record.get("tool_use_id")): record for record in hook_records}
        self._settle_refusals(hooks)
        result = self._result or {}
        error_code = self._error(self._ran_unguarded(hooks), timed_out, exit_code)
        denied, refused_tools = self._denied(hooks, policy)
        report = result.get("result")
        withheld = error_code == ERROR_POLICY_INACTIVE or not isinstance(report, str)
        return {
            "t": "verdict",
            "status": "failed" if error_code else "succeeded",
            "error_code": error_code,
            "report": "" if withheld else report,
            "session_id": result.get("session_id"),
            "commands": [
                {
                    "command": call["command"],
                    "description": call["description"],
                    "outcome": self._outcome(call["id"]),
                }
                for call in self._calls
                if call["name"] == _BASH
            ],
            "denied": denied,
            "refused_tools": refused_tools,
            "rate_limit": self._rate_limit,
            "num_turns": result.get("num_turns"),
            "cost_usd": result.get("total_cost_usd"),
            "duration_ms": elapsed_ms,
            "cli_version": self._cli_version,
            "model": self._model,
            "exit_code": exit_code,
        }
