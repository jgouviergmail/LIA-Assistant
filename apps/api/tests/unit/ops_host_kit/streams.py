"""Synthetic CLI streams, shaped like the ones measured on 2026-12-08 (CLI 2.1.287).

Every event keeps the fields the kit reads and invented values: no capture of a
real host is stored in the repository.
"""

from __future__ import annotations

import json
from typing import Any

SESSION = "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"


def line(event: dict[str, Any]) -> str:
    return json.dumps(event)


def init(version: str = "2.1.287", model: str = "claude-test-1") -> str:
    return line(
        {
            "type": "system",
            "subtype": "init",
            "cwd": "/opt/lia-ops/workspace",
            "session_id": SESSION,
            "tools": ["Bash"],
            "model": model,
            "permissionMode": "default",
            "claude_code_version": version,
        }
    )


def bash_call(call_id: str, command: str, description: str = "") -> str:
    return line(
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": call_id,
                        "name": "Bash",
                        "input": {"command": command, "description": description},
                    }
                ],
            },
            "session_id": SESSION,
        }
    )


def tool_call(call_id: str, name: str, tool_input: dict[str, Any]) -> str:
    return line(
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": call_id, "name": name, "input": tool_input}],
            },
            "session_id": SESSION,
        }
    )


def text(words: str) -> str:
    return line(
        {
            "type": "assistant",
            "message": {"role": "assistant", "content": [{"type": "text", "text": words}]},
            "session_id": SESSION,
        }
    )


def tool_result(call_id: str, output: str = "ok", *, is_error: bool = False) -> str:
    return line(
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": output,
                        "is_error": is_error,
                    }
                ],
            },
            "session_id": SESSION,
        }
    )


def permission_denied(call_id: str) -> str:
    return line(
        {
            "type": "system",
            "subtype": "permission_denied",
            "tool_name": "Bash",
            "tool_use_id": call_id,
            "decision_reason_type": "asyncAgent",
            "decision_reason": "no approval surface in this session",
            "session_id": SESSION,
        }
    )


def hook_events() -> list[str]:
    """The two lifecycle events ``--include-hook-events`` adds around a call."""
    return [
        line({"type": "system", "subtype": "hook_started", "hook_name": "PreToolUse:Bash"}),
        line(
            {
                "type": "system",
                "subtype": "hook_response",
                "hook_name": "PreToolUse:Bash",
                "stdout": "",
                "exit_code": 0,
                "outcome": "success",
            }
        ),
    ]


def rate_limit(utilization: float = 0.42, status: str = "allowed") -> str:
    return line(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": status,
                "resetsAt": 1_796_745_600,
                "rateLimitType": "seven_day",
                "utilization": utilization,
                "isUsingOverage": False,
            },
            "session_id": SESSION,
        }
    )


def result(
    report: str = "All containers are healthy.",
    *,
    is_error: bool = False,
    subtype: str = "success",
    denials: list[dict[str, Any]] | None = None,
    api_error_status: int | None = None,
) -> str:
    return line(
        {
            "type": "result",
            "subtype": subtype,
            "is_error": is_error,
            "result": report,
            "session_id": SESSION,
            "num_turns": 3,
            "total_cost_usd": 0.0125,
            "duration_ms": 7045,
            "terminal_reason": "completed",
            "api_error_status": api_error_status,
            "permission_denials": denials or [],
        }
    )


def denial(call_id: str, command: str, description: str = "") -> dict[str, Any]:
    return {
        "tool_name": "Bash",
        "tool_use_id": call_id,
        "tool_input": {"command": command, "description": description},
    }


def hook_record(call_id: str, decision: str = "pass", rule: str | None = None) -> dict[str, Any]:
    return {"tool_use_id": call_id, "decision": decision, "rule": rule}
