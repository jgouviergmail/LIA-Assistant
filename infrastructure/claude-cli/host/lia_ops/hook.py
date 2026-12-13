"""The ``PreToolUse`` hook of a run: the hard list, the approvals, the reads.

The CLI calls it before every tool call, with the call on stdin and the run's
environment. It answers what the kit owns:

1. a command the hard list refuses is DENIED, whatever was approved — on a command
   proven to be a read, the list reads its skeleton, quoted strings blanked (R61);
2. a command equal to an approved string is ALLOWED — an approval is a string,
   never a family, so the CLI's rule syntax and its globbing never decide it;
3. a command the kit's read judge proves a read is ALLOWED (``reads.py``, R60):
   reads and credentials are free (the owner's rule, 2026-12-09);
4. any other command gets NO answer: no rule of the CLI's allows it (only an
   administrator's added patterns reach the CLI), so it is refused and comes back
   to the administrator as approvable — on a card;
5. a tool that is not Bash is DENIED: a run is offered Bash alone, and the kit
   judges commands.

It fails closed. The CLI lets a call through when its hook fails (an exit code
other than 0 or 2 is a non-blocking error), so every failure — an unreadable
call, an unreadable policy, anything unforeseen — is answered ``deny`` with
exit code 0. The run also declares the hook ``onFailure: block`` for the one
failure this file cannot answer: an interpreter that does not start.

One line per call goes to the run's hook log, with no command text (the stream
has it). The runner reads it back to prove the hook met every call that ran.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping

from lia_ops import reads
from lia_ops.policy import POLICY_PATH, Policy, PolicyError, load_policy

#: JSON list of the commands the administrator approved for this run.
ENV_APPROVED = "LIA_OPS_APPROVED"
#: Where the run keeps one line per hook call.
ENV_LOG = "LIA_OPS_HOOK_LOG"

#: Rule ids of the refusals that are not a rule of the policy file.
RULE_UNREADABLE = "unreadable-call"
RULE_NO_POLICY = "policy-unavailable"
RULE_NOT_A_COMMAND = "not-a-command"
RULE_FAILED = "hook-failed"

_BASH = "Bash"


def _answer(decision: str, reason: str) -> str:
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        }
    )


def _denied(rule: str, reason: str, tool_use_id: object = None) -> tuple[str, dict[str, object]]:
    return _answer("deny", reason), {"tool_use_id": tool_use_id, "decision": "deny", "rule": rule}


def _approved(environ: Mapping[str, str]) -> frozenset[str]:
    """The approved commands; unreadable approvals approve nothing."""
    try:
        values = json.loads(environ.get(ENV_APPROVED) or "[]")
    except ValueError:
        return frozenset()
    if not isinstance(values, list):
        return frozenset()
    return frozenset(value.strip() for value in values if isinstance(value, str) and value.strip())


def answer(
    stdin_text: str, environ: Mapping[str, str], policy: Policy
) -> tuple[str, dict[str, object]]:
    """Decide one call.

    Args:
        stdin_text: The call, as the CLI wrote it on stdin.
        environ: The hook's environment (the run's).
        policy: The kit's compiled policy.

    Returns:
        What to print on stdout (empty for no answer), and the line the run's
        hook log keeps.
    """
    try:
        call = json.loads(stdin_text)
        tool, call_id = call["tool_name"], call.get("tool_use_id")
        command = call["tool_input"]["command"] if tool == _BASH else None
        if tool == _BASH and not isinstance(command, str):
            raise TypeError("a Bash call carries no command")
    except (ValueError, TypeError, KeyError, AttributeError):
        return _denied(RULE_UNREADABLE, "The operations kit could not read this call.")
    if command is None:
        return _denied(RULE_NOT_A_COMMAND, "An operations task runs shell commands only.", call_id)
    reading = reads.judge(command, policy.sql_reader_roles)
    if reading.read:
        refused = policy.hard_rule(reading.skeleton, read=True)
    else:
        refused = policy.hard_rule(command)
    if refused is not None:
        return _denied(refused.id, f"Never run from an operations task: {refused.why}", call_id)
    if command.strip() in _approved(environ):
        return (
            _answer("allow", "Approved by the administrator for this run."),
            {"tool_use_id": call_id, "decision": "allow", "rule": None, "basis": "approved"},
        )
    if reading.read:
        return (
            _answer("allow", "A read: it runs with no confirmation."),
            {"tool_use_id": call_id, "decision": "allow", "rule": None, "basis": "read"},
        )
    return "", {"tool_use_id": call_id, "decision": "pass", "rule": None}


def _log(record: dict[str, object], environ: Mapping[str, str]) -> None:
    path = environ.get(ENV_LOG)
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.write(json.dumps(record) + "\n")
    except OSError:
        # The decision stands without its line: the runner reads a missing line
        # as a call the hook did not meet, and fails the run.
        return


def _decide(stdin_text: str) -> tuple[str, dict[str, object]]:
    try:
        policy = load_policy(POLICY_PATH)
    except PolicyError:
        return _denied(RULE_NO_POLICY, "The operations kit's policy is unavailable.")
    return answer(stdin_text, os.environ, policy)


def main() -> int:
    """Read one call on stdin, answer it on stdout. Always exits 0: the answer is the verdict."""
    try:
        output, record = _decide(sys.stdin.read())
    except Exception:
        # Fail closed: an exception would exit 1, which the CLI reads as
        # « the hook failed, let the call run ».
        output, record = _denied(RULE_FAILED, "The operations kit's check failed.")
    _log(record, os.environ)
    if output:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
