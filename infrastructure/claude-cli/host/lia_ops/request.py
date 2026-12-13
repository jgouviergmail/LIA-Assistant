"""What LIA's API may ask of the kit: one run, validated here whatever the caller checked.

The kit is the last authority before the CLI. Every field has a shape and a
bound of the kit's own (``LIMITS``, published by the ``info`` verb so the API
can state them to whoever fills the request), and a refusal names the field,
never its content: the answer travels back to an API that logs it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from lia_ops import PROTOCOL
from lia_ops.policy import Policy, PolicyError
from lia_ops.stream import COMMAND_MAX_CHARS, SECRET_MIN_CHARS

#: The kit's own bounds on a request.
LIMITS = {
    "prompt_max_chars": 60_000,
    "approved_max": 20,
    "command_max_chars": COMMAND_MAX_CHARS,
    "extra_allow_max": 40,
    "timeout_min_seconds": 30,
    "timeout_max_seconds": 3_600,
}

#: The depths the CLI's ``--effort`` takes.
EFFORTS = ("low", "medium", "high", "xhigh", "max")

#: The environment variable the CLI reads each kind of credential from.
CREDENTIAL_ENV = {"oauth_token": "CLAUDE_CODE_OAUTH_TOKEN", "api_key": "ANTHROPIC_API_KEY"}

KIND_TASK = "task"
KIND_SELFTEST = "selftest"

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
#: A model alias or name: it becomes one argument of the CLI, never an option.
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\[\]:-]{0,99}")
#: One credential: long enough to be scrubbed, and made of characters JSON
#: writes as they are — the scrub replaces the literal value in JSON text, and
#: an escaped quote or backslash would hide an occurrence from it.
_CREDENTIAL = re.compile(rf"[A-Za-z0-9._~+/=-]{{{SECRET_MIN_CHARS},4096}}")

CODE_INVALID = "invalid_request"
CODE_PROTOCOL = "protocol_mismatch"


class RequestError(ValueError):
    """A request the kit refuses, by a code and the field at fault."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.field = field


@dataclass(frozen=True)
class Credential:
    """What the CLI authenticates with. Its value never shows in a representation."""

    kind: str
    value: str = field(repr=False)

    @property
    def env_name(self) -> str:
        """The environment variable the CLI reads this credential from."""
        return CREDENTIAL_ENV[self.kind]


@dataclass(frozen=True)
class RunRequest:
    """One run of the CLI."""

    run_id: str
    kind: str
    prompt: str = field(repr=False)
    model: str
    effort: str | None
    timeout_seconds: int
    approved: tuple[str, ...]
    extra_allow: tuple[str, ...]
    session_id: str
    resume: bool
    credential: Credential


def _refuse(name: str, why: str) -> RequestError:
    return RequestError(CODE_INVALID, f"{name}: {why}", name)


def _object(text: str) -> dict[str, Any]:
    """The request's body, once its protocol is the kit's."""
    try:
        body = json.loads(text)
    except ValueError as exc:
        raise RequestError(CODE_INVALID, "the request is not JSON") from exc
    if not isinstance(body, dict):
        raise RequestError(CODE_INVALID, "the request is not an object")
    if body.get("protocol") != PROTOCOL or isinstance(body.get("protocol"), bool):
        raise RequestError(CODE_PROTOCOL, f"this kit speaks protocol {PROTOCOL}")
    return body


def _run_id(body: dict[str, Any]) -> str:
    value = body.get("run_id")
    if not isinstance(value, str) or not _UUID.fullmatch(value):
        raise _refuse("run_id", "must be a lowercase UUID")
    return value


def _model(body: dict[str, Any]) -> str:
    value = body.get("model")
    if not isinstance(value, str) or not _MODEL.fullmatch(value):
        raise _refuse("model", "must be a model alias or name")
    return value


def _credential(body: dict[str, Any]) -> Credential:
    value = body.get("credential")
    if not isinstance(value, dict) or value.get("kind") not in CREDENTIAL_ENV:
        raise _refuse("credential", f"its kind must be one of {sorted(CREDENTIAL_ENV)}")
    secret = value.get("value")
    if not isinstance(secret, str) or not _CREDENTIAL.fullmatch(secret):
        raise _refuse("credential", "its value is not a token the kit can carry")
    return Credential(str(value["kind"]), secret)


def _prompt(body: dict[str, Any]) -> str:
    value = body.get("prompt")
    if not isinstance(value, str) or not value.strip():
        raise _refuse("prompt", "must be a non-empty string")
    if len(value) > LIMITS["prompt_max_chars"]:
        raise _refuse("prompt", f"exceeds {LIMITS['prompt_max_chars']} characters")
    return value


def _effort(body: dict[str, Any]) -> str | None:
    value = body.get("effort")
    if value is not None and value not in EFFORTS:
        raise _refuse("effort", f"must be one of {list(EFFORTS)} or absent")
    return value


def _timeout(body: dict[str, Any]) -> int:
    value = body.get("timeout_seconds")
    low, high = LIMITS["timeout_min_seconds"], LIMITS["timeout_max_seconds"]
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise _refuse("timeout_seconds", f"must be an integer from {low} to {high}")
    return value


def _approved(body: dict[str, Any], policy: Policy) -> tuple[str, ...]:
    value = body.get("approved", [])
    if not isinstance(value, list) or len(value) > LIMITS["approved_max"]:
        raise _refuse("approved", f"must be a list of at most {LIMITS['approved_max']} commands")
    commands: list[str] = []
    for command in value:
        typed = command.strip() if isinstance(command, str) else ""
        if not typed:
            raise _refuse("approved", "each command must be a non-empty string")
        if len(typed) > LIMITS["command_max_chars"]:
            raise _refuse("approved", f"a command exceeds {LIMITS['command_max_chars']} characters")
        # What runs is the string a person was shown: a line break, a tab or an
        # invisible character would be approved without having been read.
        if not typed.isprintable():
            raise _refuse("approved", "each command must be one line of visible characters")
        refused = policy.hard_rule(typed)
        if refused is not None:
            raise _refuse("approved", f"a command is refused by the hard rule {refused.id}")
        commands.append(typed)
    return tuple(commands)


def _extra_allow(body: dict[str, Any], policy: Policy) -> tuple[str, ...]:
    value = body.get("extra_allow", [])
    if not isinstance(value, list) or len(value) > LIMITS["extra_allow_max"]:
        raise _refuse(
            "extra_allow", f"must be a list of at most {LIMITS['extra_allow_max']} patterns"
        )
    if not all(isinstance(pattern, str) for pattern in value):
        raise _refuse("extra_allow", "each pattern must be a string")
    try:
        return policy.checked_extra_allow(value)
    except PolicyError as exc:
        raise _refuse("extra_allow", "a pattern is not one plain command family") from exc


def _session(body: dict[str, Any]) -> tuple[str, bool]:
    value = body.get("session")
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("id"), str)
        or not _UUID.fullmatch(value["id"])
        or not isinstance(value.get("resume"), bool)
    ):
        raise _refuse("session", "must hold a lowercase UUID `id` and a boolean `resume`")
    return value["id"], value["resume"]


def parse_request(text: str, policy: Policy) -> RunRequest:
    """Read and validate one run request.

    Args:
        text: The request, as the API wrote it on the gate's stdin.
        policy: The kit's policy (approved commands and added patterns are
            held to it).

    Returns:
        The request.

    Raises:
        RequestError: ``protocol_mismatch``, or ``invalid_request`` naming the
            field at fault.
    """
    body = _object(text)
    session_id, resume = _session(body)
    return RunRequest(
        run_id=_run_id(body),
        kind=KIND_TASK,
        prompt=_prompt(body),
        model=_model(body),
        effort=_effort(body),
        timeout_seconds=_timeout(body),
        approved=_approved(body, policy),
        extra_allow=_extra_allow(body, policy),
        session_id=session_id,
        resume=resume,
        credential=_credential(body),
    )


def parse_selftest_request(text: str) -> tuple[str, str, Credential]:
    """Read what the API decides of a self-test: its id, the model, the credential.

    Args:
        text: The request, as the API wrote it on the gate's stdin.

    Returns:
        The run id, the model and the credential.

    Raises:
        RequestError: As ``parse_request``.
    """
    body = _object(text)
    return _run_id(body), _model(body), _credential(body)
