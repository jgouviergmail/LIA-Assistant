"""The verdict a host's kit states for a run, as the API reads it.

The kit (``infrastructure/claude-cli/host``, ``lia_ops.stream``) is the ONE
producer of a verdict; this module is its one reader on the API's side. A
verdict of another shape is not a verdict: the run is then closed as a
protocol failure, never read in part.

Two things a verdict states are deliberately NOT read here: what the run cost
and where the account's usage window stands. The CLI runs on the
administrator's own Claude credential, and the platform records nothing a
person's own key spends.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.domains.devops.models import DevOpsRunStatus
from src.domains.devops.repository import RunSettlement

#: How a command of a run ended.
CommandEnd = Literal["ran", "failed", "refused", "never", "unknown"]

#: A verdict the API could not read.
ERROR_PROTOCOL = "verdict_unreadable"

#: The kit's rules for a refused command no approval could carry AS TYPED (more
#: than one line, or too long): the same commands, written one per line, can be
#: proposed again — unlike a command a hard rule refused, which is final.
#: Held equal to the kit's own (``lia_ops.stream``) by ``test_kit_guard.py``.
REWRITE_RULES: Final = frozenset({"not-one-line", "too-long"})


class _Read(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class CommandOutcome(_Read):
    """One command the CLI attempted."""

    command: str = Field(description="The command, as the CLI typed it.")
    description: str = Field(default="", description="What the CLI said it was for.")
    outcome: CommandEnd = Field(description="How it ended.")


class DeniedCommand(_Read):
    """One command that was refused."""

    command: str = Field(description="The command, as the CLI typed it.")
    description: str = Field(default="", description="What the CLI said it was for.")
    approvable: bool = Field(
        description="Whether the administrator's approval of this exact text would run it."
    )
    rule: str | None = Field(default=None, description="The rule that refused it for good.")
    why: str | None = Field(default=None, description="That rule's reason.")


class SelfTest(_Read):
    """What a self-test measured on the host."""

    passed: bool = Field(description="Whether every rule held.")
    checks: dict[str, bool] = Field(default_factory=dict, description="Each rule, by name.")
    not_attempted: tuple[str, ...] = Field(
        default=(), description="The canaries the model never tried."
    )


class RunContent(_Read):
    """What the journal keeps of a run's words, as ``GateVerdict.content`` stored them."""

    report: str = Field(default="", description="The CLI's final words.")
    commands: tuple[CommandOutcome, ...] = Field(default=(), description="Every command tried.")
    denied: tuple[DeniedCommand, ...] = Field(default=(), description="The refused ones, once.")
    refused_tools: tuple[str, ...] = Field(default=(), description="Refused tools, not commands.")
    stderr_tail: str = Field(default="", description="The CLI's last words on stderr.")
    selftest: SelfTest | None = Field(default=None, description="A self-test's measurement.")


def read_content(stored: Mapping[str, Any]) -> RunContent | None:
    """A run's stored content, typed.

    Args:
        stored: What the journal kept (``repository.result_of``); empty while
            the run has no verdict.

    Returns:
        The content — empty for a run with no verdict yet. None for a stored
        form this build cannot read (a row another build wrote): it is said
        unreadable, never read in part nor as « nothing ».
    """
    try:
        return RunContent.model_validate(dict(stored))
    except ValidationError:
        return None


class GateVerdict(_Read):
    """What a run did, as the host states it."""

    status: Literal["succeeded", "failed"] = Field(description="Whether the run succeeded.")
    error_code: str | None = Field(
        default=None, pattern=r"^[a-z_]{1,32}$", description="Why it failed, as a bounded word."
    )
    report: str = Field(default="", description="The CLI's final words.")
    session_id: UUID | None = Field(default=None, description="The CLI session.")
    commands: tuple[CommandOutcome, ...] = Field(default=(), description="Every command tried.")
    denied: tuple[DeniedCommand, ...] = Field(default=(), description="The refused ones, once.")
    refused_tools: tuple[str, ...] = Field(default=(), description="Refused tools, not commands.")
    duration_ms: int | None = Field(default=None, description="Wall-clock time on the host.")
    cli_version: str | None = Field(default=None, max_length=32, description="The CLI that ran.")
    model: str | None = Field(default=None, max_length=100, description="The model that ran.")
    stderr_tail: str = Field(default="", description="The CLI's last words on stderr.")
    selftest: SelfTest | None = Field(default=None, description="A self-test's measurement.")

    def content(self) -> dict[str, Any]:
        """What the journal keeps of the run, encrypted: its words, never its counters."""
        return self.model_dump(mode="json", include=set(RunContent.model_fields))

    def settlement(self) -> RunSettlement:
        """What closes the run this verdict is of."""
        succeeded = self.status == "succeeded"
        return RunSettlement(
            status=DevOpsRunStatus.SUCCEEDED if succeeded else DevOpsRunStatus.FAILED,
            error_code=None if succeeded else (self.error_code or "cli_error"),
            session_id=self.session_id,
            result=self.content(),
            commands_count=len(self.commands),
            denied_count=len(self.denied),
            duration_ms=self.duration_ms,
            cli_version=self.cli_version,
            model=self.model,
        )


__all__ = [
    "ERROR_PROTOCOL",
    "REWRITE_RULES",
    "CommandEnd",
    "CommandOutcome",
    "DeniedCommand",
    "GateVerdict",
    "RunContent",
    "SelfTest",
    "read_content",
]
